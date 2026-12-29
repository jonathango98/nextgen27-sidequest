"""Load test of a whole game day, on a PR preview (ARCH-070 to ARCH-072, DEC-066, DEC-089).

Fake players join over a short spread, then play: My Code polling, scanning each other,
icebreakers, and every player page. Halfway, everyone checks in to a session, the game pauses,
the session ends, and everyone writes a takeaway. At the end an admin unlocks Wrapped and
everyone opens it at once. Ushers, admins, and screens work the whole time.

It prints how fast each page answered and whether any failed, then PASS or FAIL for each group
against the p95 target. Every number comes from `load_test` in foundation/game-config.yaml
(AI-013).

It pauses the game and unlocks Wrapped, which can't be undone, so use a PR preview: its
database is thrown away when the PR closes. The host must be listed in LOAD_TEST_ALLOWED_HOSTS
(comma-separated), which you set on your own machine, so the test never runs against production
by mistake. The preview's staff passwords come from SQ_PREVIEW_ADMIN_PASSWORD and
SQ_PREVIEW_USHER_PASSWORD (SAFE-030).

Run from the repo root: python -m scripts.load_test --base-url https://<preview host>
Add --scale 2 for twice the players, to find where it breaks.
"""

import argparse
import asyncio
import html
import math
import os
import random
import re
import secrets
import sys
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx2
import zxingcpp
from PIL import Image

from app.auth import csrf
from app.config import load_config
from app.services import staff
from app.services.booths import ITEM_NUMBER_MAX
from app.services.sessions import LOCAL_INPUT_FORMAT

ALLOWED_HOSTS_ENV = "LOAD_TEST_ALLOWED_HOSTS"

# Fake players are named "Load Test" / "Player <run>-<n>", so they are easy to spot and remove.
FIRST_NAME = "Load Test"

# Tool settings, not game numbers.
TIMEOUT_SECONDS = 30  # a request slower than this counts as failed
RELOGIN_EVERY = (
    10  # one player in this many logs out and in again (ARCH-031 limits logins)
)
QR_PIXELS_PER_MODULE = 4
HTMX = {"HX-Request": "true"}

# What a player opens between scans, one page each time.
PLAYER_PAGES = ("/", "/quests", "/box", "/summary", "/journal", "/wrapped", "/scan")
ADMIN_PAGES = (
    "/admin",
    "/admin/players",
    "/admin/audit",
    "/admin/activity",
    "/admin/review",
    "/admin/sessions",
    "/admin/booths",
    "/admin/hidden-items",
    "/admin/staff",
    "/admin/churches",
)

CHURCH_OPTION = re.compile(r'<option value="(\d+)"')
REFRESH = re.compile(r"load delay:(\d+)s")
WRAPPED_WAIT = re.compile(r"load delay:(\d+)ms")
INCOMING = re.compile(r'hx-get="(/code/incoming\?since=\d+)"')
SVG = re.compile(r'<svg[^>]*class="segno".*?</svg>', re.DOTALL)
STATIC = re.compile(r'(?:href|src)="(/static/[^"]+)"')
NEXT_VIEW = re.compile(r'hx-get="([^"]+)"')
SCREEN_LINK = re.compile(r'class="screen-link" href="([^"]+)"')
SELECT = re.compile(r'<select[^>]* name="(answer_[^"]+)".*?</select>', re.DOTALL)
OPTION = re.compile(r'<option value="([^"]+)"')


class LoadTestError(Exception):
    pass


@dataclass(frozen=True)
class Profile:
    signups: int
    spread_seconds: float
    play_seconds: float
    p95_target_ms: float
    ushers: int
    admins: int
    screens: int
    player_every_seconds: float
    staff_every_seconds: float


@dataclass(frozen=True)
class Result:
    phase: str
    route: str
    ms: float
    ok: bool
    why: str = ""  # for a failed request: the HTTP status or the error type
    recovered: bool = False  # a failed My Code refresh whose retry worked (DEC-031)


def profile_from_config(cfg: dict, scale: float = 1) -> Profile:
    lt = cfg["load_test"]  # ARCH-072, ARCH-070
    return Profile(
        signups=max(round(lt["signups"] * scale), 2),
        spread_seconds=lt["signup_spread_seconds"],
        play_seconds=lt["play_minutes"] * 60,
        p95_target_ms=lt["p95_target_ms"],
        ushers=lt["ushers"],
        admins=lt["admins"],
        screens=lt["screens"],
        player_every_seconds=lt["player_action_every_seconds"],
        staff_every_seconds=lt["staff_action_every_seconds"],
    )


def check_host(base_url: str, allowed: str | None) -> None:
    """ARCH-071, DEC-066: never production. Refuse any host not listed in LOAD_TEST_ALLOWED_HOSTS."""
    host = urlsplit(base_url).hostname
    hosts = {h.strip().lower() for h in (allowed or "").split(",") if h.strip()}
    if not host or host.lower() not in hosts:
        raise LoadTestError(
            f"Refused: {host or base_url!r} is not in {ALLOWED_HOSTS_ENV}. "
            "Add your PR preview host there. Never production."
        )


def staff_logins(env) -> dict[str, tuple[str, str]]:
    """The preview's fake staff accounts by role: (username, password)."""
    missing = [name for _, _, name in staff.PREVIEW_ACCOUNTS if not env.get(name)]
    if missing:
        raise LoadTestError(f"Set {' and '.join(missing)} to the preview's passwords.")
    return {role: (user, env[name]) for user, role, name in staff.PREVIEW_ACCOUNTS}


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile: pct% of the values are at or below the result."""
    ordered = sorted(values)
    return ordered[max(math.ceil(pct / 100 * len(ordered)) - 1, 0)]


def summarize(results: list[Result], target_ms: float) -> tuple[list[str], bool]:
    header = ("phase", "route", "requests", "failed", "p50 ms", "p95 ms", "max ms")
    lines = ["{:<8} {:<28} {:>8} {:>6} {:>7} {:>7} {:>7}".format(*header)]
    groups: dict[tuple[str, str], list[Result]] = {}
    phases: dict[str, list[Result]] = {}
    for r in results:
        groups.setdefault((r.phase, r.route), []).append(r)
        phases.setdefault(r.phase, []).append(r)
    for (phase, route), rs in groups.items():
        ms = [r.ms for r in rs]
        lines.append(
            f"{phase:<8} {route:<28} {len(rs):>8} {sum(not r.ok for r in rs):>6} "
            f"{percentile(ms, 50):>7.0f} {percentile(ms, 95):>7.0f} {max(ms):>7.0f}"
        )
    if not results:
        return [*lines, "FAIL: no requests were made"], False
    passed = True
    # Each group on its own, so many fast polls can't hide slow pages.
    for phase, rs in [*phases.items(), ("all", results)]:
        p95 = percentile([r.ms for r in rs], 95)
        failed = sum(not r.ok and not r.recovered for r in rs)
        recovered = sum(r.recovered for r in rs)
        good = p95 < target_ms and failed == 0
        passed = passed and good
        lines.append(
            f"{'PASS' if good else 'FAIL'} {phase}: p95 {p95:.0f} ms (target under "
            f"{target_ms:.0f} ms, ARCH-070), {failed} of {len(rs)} requests failed, "
            f"{recovered} more worked on retry like the page does (DEC-031)"
        )
    reasons: dict[tuple[str, str, bool], int] = {}
    for r in results:
        if not r.ok:
            key = (r.route, r.why, r.recovered)
            reasons[key] = reasons.get(key, 0) + 1
    for (route, why, ok_on_retry), n in reasons.items():
        retry = ", worked on retry" if ok_on_retry else ""
        lines.append(f"Failed: {n} x {route}: {why}{retry}")
    return lines, passed


def read_code(svg: str) -> str:
    """Read a QR code the way a camera does: draw the page's picture, then scan it."""
    size = int(re.search(r'viewBox="0 0 (\d+)', svg)[1])
    image = Image.new("L", (size, size), 255)
    x = y = 0.0
    # segno draws each row as strokes: M start, m move, h dark run.
    for command, numbers in re.findall(
        r"([Mmh])([^Mmh]*)", re.search(r' d="([^"]+)"', svg)[1]
    ):
        n = [float(v) for v in re.findall(r"-?\d*\.?\d+", numbers)]
        if command == "h":
            image.paste(0, (int(x), int(y), int(x + n[0]), int(y) + 1))
            x += n[0]
        elif command == "M":
            x, y = n
        else:
            x, y = x + n[0], y + n[1]
    side = size * QR_PIXELS_PER_MODULE
    found = zxingcpp.read_barcodes(image.resize((side, side), Image.Resampling.NEAREST))
    if not found:
        raise LoadTestError("Could not read a QR code from the page.")
    return found[0].text


@dataclass
class Day:
    """What everyone at the event shares."""

    base_url: str
    profile: Profile
    cfg: dict
    logins: dict[str, tuple[str, str]]
    transport: httpx2.AsyncBaseTransport | None = None
    run_id: str = field(
        default_factory=lambda: datetime.now(UTC).strftime("%m%d%H%M%S")
    )
    results: list[Result] = field(default_factory=list)
    devices: list[Device] = field(default_factory=list)
    players: list[Player] = field(default_factory=list)
    items: list[int] = field(default_factory=list)
    booths: list[str] = field(default_factory=list)
    screen_path: str = ""
    hall_path: str = ""
    hall_svg: str = ""
    session_id: str = ""
    paused: bool = False
    over: bool = False
    lag_ms: float = 0.0


class Device:
    """One phone, laptop, or screen: its own cookies, and a note of every request's time."""

    def __init__(self, day: Day, phase: str):
        self.day = day
        self.phase = phase
        self.cached: set[str] = set()
        self.client = httpx2.AsyncClient(
            base_url=day.base_url, transport=day.transport, timeout=TIMEOUT_SECONDS
        )
        day.devices.append(self)

    async def request(
        self, method: str, url: str, route: str = "", ok=(200,), check=None, **kwargs
    ):
        """The response, or None if it failed. `ok` lists the statuses that are fine here."""
        start = time.perf_counter()
        try:
            response = await self.client.request(method, url, **kwargs)
            good = response.status_code in ok and (check is None or check(response))
            why = "" if good else f"HTTP {response.status_code}"
        except httpx2.HTTPError as error:
            response, good, why = None, False, type(error).__name__
        ms = (time.perf_counter() - start) * 1000
        route = f"{method} {route or url}"
        self.day.results.append(Result(self.phase, route, ms, good, why))
        self.last = len(self.day.results) - 1  # this device's latest result
        if good and method == "GET" and not url.startswith("/static/"):
            await self.load_static(response)
        return response if good else None

    async def load_static(self, page: httpx2.Response) -> None:
        """Styles and scripts, once per device, like a browser's cache (ARCH-073)."""
        if "text/html" not in page.headers.get("content-type", ""):
            return
        new = set(STATIC.findall(page.text)) - self.cached
        self.cached |= new
        await asyncio.gather(
            *(self.request("GET", html.unescape(u), "/static files") for u in new)
        )

    async def get(self, url: str, route: str = "", **kwargs):
        return await self.request("GET", url, route, **kwargs)

    async def post(self, url: str, data: dict, route: str = "", htmx=True, **kwargs):
        data = {csrf.FIELD: self.client.cookies.get(csrf.COOKIE, ""), **data}
        headers = HTMX if htmx else {}
        return await self.request(
            "POST", url, route, data=data, headers=headers, **kwargs
        )


class Player(Device):
    def __init__(self, day: Day, n: int):
        super().__init__(day, "join")
        self.n = n
        self.details: dict[str, str] = {}
        self.pin = "".join(
            secrets.choice("0123456789") for _ in range(day.cfg["auth"]["pin_digits"])
        )
        self.met: set[int] = set()
        self.svg = ""
        self.showing = False  # My Code is on the screen, so others can scan it
        self.errands = n  # so players don't all open the same page

    async def join(self) -> bool:
        """The three join steps a phone takes, then Home (API-002: HTMX headers)."""
        page = await self.get("/join", check=lambda r: CHURCH_OPTION.search(r.text))
        if page is None:
            return False
        self.details = {
            "first_name": FIRST_NAME,
            "last_name": f"Player {self.day.run_id}-{self.n + 1}",
            "church_id": random.choice(CHURCH_OPTION.findall(page.text)),
            "age_18_plus": "yes",  # fake adults only, no minors' data (SAFE-030)
        }
        pins = {"step": "pin", "pin": self.pin, "pin_again": self.pin}
        return bool(
            await self.post("/join", self.details, "/join details")
            and await self.post(
                "/join",
                {**self.details, **pins},
                "/join pin",
                ok=(204,),
                check=lambda r: "HX-Redirect" in r.headers,
            )
            and await self.get("/")
        )

    async def play(self, until: float) -> None:
        """Keep My Code open, polling like the page does (ARCH-074), with regular errands."""
        every = self.day.profile.player_every_seconds
        errand_at = time.monotonic() + random.random() * every
        poll = self.day.cfg["qr"]["incoming_poll_seconds"]
        incoming, refresh_at = await self.open_code()
        poll_at = time.monotonic() + poll
        while (now := time.monotonic()) < until:
            if now >= errand_at:
                errand_at += every
                self.showing = False
                await self.errand()
            elif now >= refresh_at:
                refresh_at = await self.refresh_code()
                continue
            elif now >= poll_at:
                poll_at = now + poll
                note = incoming and await self.get(
                    incoming, "/code/incoming", ok=(204,)
                )
                if note and "HX-Redirect" in note.headers:
                    self.showing = False
                    await self.answer(note.headers["HX-Redirect"])
                elif incoming:
                    continue
            else:
                await asyncio.sleep(min(errand_at, refresh_at, poll_at, until) - now)
                continue
            # Back to My Code after an errand or an icebreaker.
            incoming, refresh_at = await self.open_code()
            poll_at = time.monotonic() + poll
        self.showing = False

    def _keep_code(self, page: httpx2.Response | None) -> float:
        """Keep the code on the screen. Returns when the page asks for the next one."""
        wait = self.day.cfg["qr"]["rotation_seconds"]
        if page is not None:
            self.svg = SVG.search(page.text)[0]
            self.showing = True
            wait = int(REFRESH.search(page.text)[1])
        return time.monotonic() + wait

    async def open_code(self) -> tuple[str, float]:
        page = await self.get("/code")
        incoming = INCOMING.search(page.text)[1] if page else ""
        return incoming, self._keep_code(page)

    async def refresh_code(self) -> float:
        """DEC-031: the page tries a failed refresh again, so a retry that works isn't a failure."""
        page = await self.get("/code/qr")
        if page is None:
            failed_at = self.last
            await asyncio.sleep(self.day.cfg["qr"]["poll_retry_seconds"])
            page = await self.get("/code/qr", "/code/qr retry")
            if page is not None:
                results = self.day.results
                results[failed_at] = replace(results[failed_at], recovered=True)
        return self._keep_code(page)

    async def errand(self) -> None:
        self.errands += 1
        await self.scan_friend()
        await self.get(PLAYER_PAGES[self.errands % len(PLAYER_PAGES)])

    async def scan_friend(self) -> None:
        friends = [
            p
            for p in self.day.players
            if p.showing and p is not self and p.n not in self.met
        ]
        if not friends:
            return
        friend = random.choice(friends)
        self.met.add(friend.n)
        friend.met.add(self.n)
        # 409: they scanned each other at the same moment.
        met = await self.post(
            "/scan", {"payload": read_code(friend.svg)}, "/scan friend", ok=(204, 409)
        )
        if met is not None and "HX-Redirect" in met.headers:
            await self.answer(met.headers["HX-Redirect"])

    async def answer(self, path: str) -> None:
        """The icebreaker: type the friend's answer, or pick their verse (GAME-015)."""
        page = await self.get(path, "/connections/{id}")
        if page is None:
            return
        if 'name="book"' in page.text:
            data = {"book": "John", "chapter": "3", "verse": "16"}
            await self.get("/bible/verse", params=data)
        elif 'name="answer"' in page.text:
            data = {"answer": "Load test answer"}
        else:
            return
        await self.post(f"{path}/answer", data, "/connections/{id}/answer")

    async def check_in(self) -> None:
        self.phase = "checkin"
        payload = read_code(self.day.hall_svg)
        await self.post("/scan", {"payload": payload}, "/scan session")

    async def write_takeaway(self) -> None:
        self.phase = "journal"
        await self.get("/journal/new")
        words = " ".join(["load"] * self.day.cfg["limits"]["journal_min_words"])
        visibility = ("private", "shared_named", "shared_anonymous")[self.n % 3]
        saved = await self.post(
            "/journal",
            {"session": self.day.session_id, "text": words, "visibility": visibility},
            ok=(204,),
        )
        if saved is not None:
            await self.get(saved.headers["HX-Redirect"], "/journal")

    async def log_in_again(self) -> None:
        self.phase = "login"
        await self.post("/logout", {}, htmx=False, ok=(200, 204, 303))
        await self.get("/login")
        await self.post("/login", {**self.details, "pin": self.pin}, ok=(204,))

    async def open_wrapped(self) -> None:
        self.phase = "wrapped"
        page = await self.get("/wrapped", "/wrapped loading")
        if page is None:
            return
        # WRAP-034: the first time, the page waits a random moment, then asks for the cards.
        wait = WRAPPED_WAIT.search(page.text)
        await asyncio.sleep(int(wait[1]) / 1000 if wait else 0)
        page = await self.get(
            "/wrapped", headers=HTMX, check=lambda r: "/wrapped/card/" in r.text
        )
        if page is not None:
            cards = re.findall(r"/wrapped/card/\d+\.png", page.text)
            await self.get(random.choice(cards), "/wrapped/card/{n}.png")


class Staff(Device):
    def __init__(self, day: Day, role: str):
        super().__init__(day, role)
        self.role = role
        self.turns = 0

    async def log_in(self) -> None:
        username, password = self.day.logins[self.role]
        await self.get("/staff/login")
        data = {"username": username, "password": password}
        if await self.post("/staff/login", data, ok=(204,)) is None:
            why = self.day.results[self.last].why
            raise LoadTestError(f"{username} could not log in: {why}")
        await self.get(f"/{self.role}")

    async def work(self) -> None:
        every = self.day.profile.staff_every_seconds
        await asyncio.sleep(random.random() * every)
        while not self.day.over:
            if not self.day.paused:
                await self.turn()
                self.turns += 1
            await asyncio.sleep(every)


class Usher(Staff):
    async def turn(self) -> None:
        showing = [p for p in self.day.players if p.showing]
        if not showing:
            return
        payload = {"payload": read_code(random.choice(showing).svg)}
        # 409: nothing to claim, or already visited or turned in. 423: paused a moment ago.
        fine = {"ok": (200, 409, 423)}
        job = self.turns % 5
        if job == 0:
            await self.get("/usher/players", params={"q": FIRST_NAME})
            await self.post("/usher/scan", payload)
        elif job == 1:
            await self.post("/usher/box-claim", payload, **fine)
        elif job == 2 and self.day.items:
            item = {"item_number": str(self.day.items.pop())}
            await self.post("/usher/hidden-item", {**payload, **item}, **fine)
        else:
            booth = {"booth": random.choice(self.day.booths)}
            form = await self.post("/usher/booth", {**payload, **booth}, **fine)
            ticket = form and re.search(r'name="ticket" value="([^"]+)"', form.text)
            if ticket:  # GAME-046: a booth with questions
                answers = {
                    s[1]: html.unescape(OPTION.search(s[0])[1])
                    for s in SELECT.finditer(form.text)
                }
                data = {**booth, "ticket": html.unescape(ticket[1]), **answers}
                await self.post("/usher/booth", data, "/usher/booth answers", **fine)


class Admin(Staff):
    async def turn(self) -> None:
        await self.get(ADMIN_PAGES[self.turns % len(ADMIN_PAGES)])
        if self.turns % 2:
            await self.award_and_undo()
        else:
            await self.approve_note()

    async def approve_note(self) -> None:
        page = await self.get("/admin/review")
        notes = re.findall(r'data-note="([^"]+)"', page.text) if page else []
        if notes:
            # 404, 409: another admin just reviewed it.
            await self.post(
                f"/admin/review/{random.choice(notes)}",
                {"status": "pending", "outcome": "approve"},
                "/admin/review/{id}",
                ok=(200, 404, 409),
            )

    async def award_and_undo(self) -> None:
        name = f"Player {self.day.run_id}"
        found = await self.get("/admin/players", "/admin/players?q", params={"q": name})
        ids = re.findall(r"player=([^\"&]+)", found.text) if found else []
        if not ids:
            return
        path = f"/admin/players/{random.choice(ids)}"
        data = {"amount": "1", "note": "load test"}
        done = await self.post(
            f"{path}/award", data, "/admin/players/{id}/award", htmx=False, ok=(303,)
        )
        page = done and await self.get(
            done.headers["location"], "/admin/players?player"
        )
        entry = page and re.search(r'name="entry" value="(\d+)"', page.text)
        if entry:
            await self.post(
                f"{path}/undo",
                {"entry": entry[1], "note": "load test"},
                "/admin/players/{id}/undo",
                htmx=False,
                ok=(303, 400),
                # 400 is fine only when another admin just undid the same entry (DEC-085).
                check=lambda r: r.is_redirect or "already undone" in r.text,
            )

    async def must(self, response) -> httpx2.Response:
        if response is None:
            last = self.day.results[self.last]
            raise LoadTestError(f"Setup stopped: {last.route} answered {last.why}")
        return response

    async def set_game(self, state: str) -> None:
        await self.must(
            await self.post(
                "/admin/game-state", {"state": state}, htmx=False, ok=(303,)
            )
        )

    async def set_up(self) -> None:
        """What an admin does before the doors open: game on, a booth, items, and a session."""
        day = self.day
        await self.set_game("on")
        console = await self.must(await self.get("/admin"))
        link = SCREEN_LINK.search(console.text)
        if not link:
            raise LoadTestError("The preview has no main screen link (SQ_SCREEN_KEY).")
        day.screen_path = _path(link[1])

        name = f"Load Test Booth {day.run_id}"
        await self.must(
            await self.post("/admin/booths", {"name": name}, htmx=False, ok=(303,))
        )
        page = await self.must(await self.get("/admin/hidden-items"))
        taken = {int(n) for n in re.findall(r'data-item="(\d+)"', page.text)}
        free = [n for n in range(1, ITEM_NUMBER_MAX + 1) if n not in taken]
        day.items = random.sample(free, day.profile.ushers)
        for number in day.items:
            data = {"action": "add", "number": str(number)}
            await self.must(
                await self.post("/admin/hidden-items", data, htmx=False, ok=(303,))
            )

        title = f"Load Test Session {day.run_id}"
        data = {"title": title, "starts_at": "", "checkin_open_minutes": ""}
        await self.must(await self.post("/admin/sessions", data, htmx=False, ok=(303,)))
        page = await self.must(await self.get("/admin/sessions"))
        row = page.text[page.text.index(title) :]
        day.session_id = re.search(r"/admin/sessions/([^/\"]+)/hall-link", row)[1]
        zone = ZoneInfo(day.cfg["game"]["timezone"])
        # Later than the whole test, which closes check-in itself by ending the session.
        length = 2 * day.profile.spread_seconds + day.profile.play_seconds
        closes = datetime.now(zone) + timedelta(hours=1, seconds=length)
        data = {"checkin_closes_at": closes.strftime(LOCAL_INPUT_FORMAT)}
        page = await self.must(await self.session_action("hall-link", data))
        row = page.text[page.text.index(title) :]
        day.hall_path = _path(re.search(r'href="([^"]+)"[^>]*data-hall-link', row)[1])
        await self.must(await self.session_action("open-checkin", {}))

    async def session_action(self, action: str, data: dict):
        path = f"/admin/sessions/{self.day.session_id}/{action}"
        return await self.post(path, data, f"/admin/sessions/{{id}}/{action}")


class Screen(Device):
    def __init__(self, day: Day):
        super().__init__(day, "screen")

    async def show_views(self) -> None:
        """The main screen: a new view every rotate_seconds (API-031)."""
        every = self.day.cfg["main_screen"]["rotate_seconds"]
        page = await self.get(self.day.screen_path, "/screen")
        while not self.day.over:
            await asyncio.sleep(every)
            view = NEXT_VIEW.search(page.text) if page else None
            if view:
                url = html.unescape(view[1])
                page = await self.get(url, urlsplit(url).path, headers=HTMX) or page
            else:
                page = await self.get(self.day.screen_path, "/screen")

    async def show_hall(self) -> None:
        """The hall check-in code, asked for again when it changes (GAME-020)."""
        headers = {}
        while not self.day.over:
            route = "/screen/checkin/{id}"
            page = await self.get(self.day.hall_path, route, headers=headers)
            headers = HTMX
            wait = self.day.cfg["qr"]["poll_retry_seconds"]
            if page is not None:
                svg = SVG.search(page.text)
                self.day.hall_svg = svg[0] if svg else self.day.hall_svg
                wait = int(REFRESH.search(page.text)[1])
            until = time.monotonic() + wait
            while not self.day.over and (left := until - time.monotonic()) > 0:
                await asyncio.sleep(min(left, 1))


def _path(link: str) -> str:
    parts = urlsplit(html.unescape(link))
    return f"{parts.path}?{parts.query}"


async def _spread(day: Day, actions) -> list:
    """Start each action a little after the one before, over signup_spread_seconds."""
    actions = list(actions)
    gap = day.profile.spread_seconds / len(actions) if actions else 0

    async def one(n, action):
        await asyncio.sleep(n * gap)
        return await action()

    return await asyncio.gather(*(one(n, a) for n, a in enumerate(actions)))


async def _connect(day: Day) -> None:
    """Open every phone's connection, not timed. 300 at once from one computer takes over a
    second, which real phones, each on its own, never wait for."""
    await asyncio.gather(
        *(p.client.get("/health") for p in day.players), return_exceptions=True
    )


async def _play(day: Day, seconds: float) -> None:
    await _connect(day)
    until = time.monotonic() + seconds
    for p in day.players:
        p.phase = "play"
    await asyncio.gather(*(p.play(until) for p in day.players))


async def _program(day: Day, admin: Admin) -> None:
    """The day itself, one part after another."""
    half = day.profile.play_seconds / 2
    phones = [Player(day, n) for n in range(day.profile.signups)]
    joined = await _spread(day, [p.join for p in phones])
    day.players = [p for p, ok in zip(phones, joined, strict=True) if ok]
    await _play(day, half)

    await _spread(day, [p.check_in for p in day.players])
    day.paused = True  # the session starts
    await admin.set_game("paused")
    for p in day.players:
        p.phase = "paused"
    await _connect(day)
    await asyncio.gather(*(p.get("/") for p in day.players))
    await admin.must(await admin.session_action("end", {}))  # GAME-026: game on again
    day.paused = False
    await _spread(day, [p.write_takeaway for p in day.players])
    await _spread(day, [p.log_in_again for p in day.players[::RELOGIN_EVERY]])
    await _play(day, half)

    await admin.must(
        await admin.post("/admin/wrapped/unlock", {}, htmx=False, ok=(303,))
    )
    await asyncio.gather(*(p.open_wrapped() for p in day.players))


async def _watch_lag(day: Day) -> None:
    """How late this computer runs. A big lag means the numbers blame the app for our own delay."""
    while not day.over:
        start = time.monotonic()
        await asyncio.sleep(0.1)
        day.lag_ms = max(day.lag_ms, (time.monotonic() - start - 0.1) * 1000)


async def run(day: Day) -> list[Result]:
    profile = day.profile
    helpers: list[asyncio.Task] = []
    try:
        admins = [Admin(day, "admin") for _ in range(profile.admins)]
        for admin in admins:
            await admin.log_in()
        await admins[0].set_up()
        ushers = [Usher(day, "usher") for _ in range(profile.ushers)]
        for usher in ushers:
            await usher.log_in()
        console = await ushers[0].get("/usher")
        day.booths = CHURCH_OPTION.findall(console.text) if console else []
        jobs = [
            *(s.work() for s in [*admins, *ushers]),
            *(Screen(day).show_views() for _ in range(profile.screens)),
            Screen(day).show_hall(),
            _watch_lag(day),
        ]
        helpers = [asyncio.create_task(job) for job in jobs]
        await _program(day, admins[0])
        recap = day.screen_path.replace("/screen?", "/screen/recap?")
        await Screen(day).get(recap, "/screen/recap")
        day.over = True
        await asyncio.gather(*helpers)
    finally:
        for task in helpers:
            task.cancel()
        await asyncio.gather(*(d.client.aclose() for d in day.devices))
    return day.results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m scripts.load_test")
    parser.add_argument("--base-url", required=True, help="the PR preview address")
    parser.add_argument(
        "--scale", type=float, default=1, help="times the normal number of players"
    )
    args = parser.parse_args(argv)
    try:
        check_host(args.base_url, os.environ.get(ALLOWED_HOSTS_ENV))
        cfg = load_config()
        profile = profile_from_config(cfg, args.scale)
        day = Day(args.base_url, profile, cfg, staff_logins(os.environ))
        print(
            f"{profile.signups} fake players, {profile.ushers} ushers, {profile.admins} "
            f"admins, {profile.screens} main screens, and a hall screen, with "
            f"{profile.play_seconds / 60:.0f} min of play.",
            flush=True,
        )
        results = asyncio.run(run(day))
    except LoadTestError as error:
        print(error, file=sys.stderr)
        return 2
    lines, passed = summarize(results, profile.p95_target_ms)
    print("\n".join(lines))
    print(f"This computer ran at most {day.lag_ms:.0f} ms late.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
