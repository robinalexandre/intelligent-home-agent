from datetime import date, datetime, time, timedelta
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

import httpx
import pytest
import respx

from intelligent_home_agent.prompts import PromptConfig, build_system_prompt
from intelligent_home_agent.tools import ToolError, Withings, WithingsAuth
from intelligent_home_agent.tools.withings import (
    HEART_URL,
    MEASURE_URL,
    MEASURE_V2_URL,
    SLEEP_URL,
    TOKEN_URL,
)
from intelligent_home_agent.tools.withings_health import build_withings_health_tools

TZ = "Europe/Paris"
ZONE = ZoneInfo(TZ)


def ok(body):
    return httpx.Response(200, json={"status": 0, "body": body})


def form(request):
    return {k: v[0] for k, v in parse_qs(request.content.decode()).items()}


def token():
    body = {"access_token": "a1", "expires_in": 10800, "refresh_token": "r2"}
    return ok(body)


def tools(http, tmp_path):
    auth = WithingsAuth(http, "c1", "s1", "r1", tmp_path / "withings.json")
    return {t.name: t for t in build_withings_health_tools(Withings(http, auth), TZ)}


def today():
    return datetime.now(ZONE).date()


def day(days_ago, steps, **extra):
    return {
        "date": (today() - timedelta(days=days_ago)).isoformat(),
        "steps": steps,
        "distance": steps * 0.75,
        "totalcalories": 2200,
        **extra,
    }


def by_action(activities, intraday=None):
    def answer(request):
        sent = form(request)
        if sent["action"] == "getactivity":
            return ok({"activities": activities, "more": False, "offset": 0})
        if intraday is None:
            return httpx.Response(200, json={"status": 2554, "body": {}})
        return ok({"series": intraday})

    return answer


@respx.mock
async def test_todays_steps_come_from_what_the_watch_synced_with_the_weeks_trend(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    activities = [day(n, 10000) for n in range(8, 31)]
    activities += [day(n, 6000, soft=1800, moderate=1200, intense=600, active=1800) for n in (1, 2)]
    activities += [day(n, 8000) for n in range(3, 8)]
    # Two devices counting the same walk: the larger count is kept, never the sum.
    activities.append(day(1, 2000))
    activities.append(day(0, 3000, calories=120, hr_average=72, hr_min=55, hr_max=130))
    midnight = datetime.combine(today(), time(), ZONE)
    slices = {
        str(int((midnight + timedelta(hours=9)).timestamp())): {"steps": 2500, "distance": 1900},
        str(int((midnight + timedelta(hours=10)).timestamp())): {"steps": 1500, "elevation": 3},
    }
    route = respx.post(MEASURE_V2_URL).mock(side_effect=by_action(activities, slices))
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_daily_activity"].handler({}, ctx)

    assert ctx.account_read
    now = result["today"]
    assert now["steps"] == 4000
    assert now["distance_km"] == 2.2
    assert now["floors"] == 3
    assert now["heart_rate_max_bpm"] == 130
    assert now["synced_until"] == "10:00"
    assert "sync" in result["note"]
    last_7 = result["daily_averages"]["last_7_days"]
    assert last_7["steps_avg"] == round((6000 * 2 + 8000 * 5) / 7)
    assert last_7["active_minutes_avg"] == 30
    assert result["daily_averages"]["last_30_days"]["steps_avg"] == round(
        (6000 * 2 + 8000 * 5 + 10000 * 23) / 30
    )
    assert result["steps_trend_percent"]["last_7_vs_previous_7_days"] == -26
    # The period (7 days ending today) counts today so far.
    assert result["period"]["steps_total"] == 6000 * 2 + 8000 * 4 + 4000
    assert result["period"]["days_with_data"] == 7
    assert [d["steps"] for d in result["by_day"]] == [8000] * 4 + [6000] * 2
    assert result["by_day"][-1]["light_minutes"] == 30
    sent = [form(c.request) for c in route.calls]
    activity = next(s for s in sent if s["action"] == "getactivity")
    assert "steps" in activity["data_fields"].split(",")
    assert activity["enddateymd"] == today().isoformat()
    assert any(s["action"] == "getintradayactivity" for s in sent)


@respx.mock
async def test_without_the_intraday_data_today_is_the_days_summary(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    respx.post(MEASURE_V2_URL).mock(side_effect=by_action([day(0, 5200), day(1, 9000)]))
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_daily_activity"].handler({"days": 1}, ctx)

    assert result["today"]["steps"] == 5200
    assert "synced_until" not in result["today"]
    assert result["period"]["steps_total"] == 5200
    assert result["by_day"] == []


@respx.mock
async def test_no_activity_says_so(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    respx.post(MEASURE_V2_URL).mock(side_effect=by_action([], {}))
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_daily_activity"].handler({}, ctx)

    assert result["today"] is None
    assert result["note"].startswith("No activity")


@respx.mock
async def test_a_missing_access_says_to_log_in_again(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    respx.post(MEASURE_V2_URL).mock(return_value=httpx.Response(200, json={"status": 2554}))
    respx.post(SLEEP_URL).mock(return_value=httpx.Response(200, json={"status": 2554}))
    async with httpx.AsyncClient() as http:
        found = tools(http, tmp_path)
        with pytest.raises(ToolError, match="user.activity access.*withings_login"):
            await found["get_daily_activity"].handler({}, ctx)
        with pytest.raises(ToolError, match="sleep needs the user.activity.*withings_login"):
            await found["get_sleep"].handler({}, ctx)


def sleep(days_ago, bed_hour, bed_minute, hours, **data):
    wake_day = today() - timedelta(days=days_ago)
    bed = datetime.combine(wake_day, time(), ZONE) + timedelta(hours=bed_hour, minutes=bed_minute)
    if bed_hour >= 12:
        bed -= timedelta(days=1)
    end = bed + timedelta(hours=hours)
    return {
        "date": wake_day.isoformat(),
        "startdate": int(bed.timestamp()),
        "enddate": int(end.timestamp()),
        "data": data,
    }


@respx.mock
async def test_last_nights_sleep_comes_with_the_weeks_averages(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    series = [
        sleep(1, 23, 30, 8, total_sleep_time=7 * 3600, sleep_score=80),
        # A nap the same day is not that night.
        sleep(0, 15, 0, 0.5, total_sleep_time=1500),
        sleep(
            0,
            0,
            30,
            7,
            lightsleepduration=3 * 3600,
            deepsleepduration=3600 + 1800,
            remsleepduration=3600,
            durationtosleep=900,
            wakeupcount=2,
            wakeupduration=1200,
            sleep_score=72,
            hr_average=54,
            hr_min=47,
            hr_max=70,
            rr_average=14,
            snoring=0,
            snoringepisodecount=0,
        ),
    ]
    route = respx.post(SLEEP_URL).mock(return_value=ok({"series": series, "more": False}))
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_sleep"].handler({}, ctx)

    assert ctx.account_read
    night = result["last_night"]
    assert night["bedtime"] == "00:30"
    assert night["wake_time"] == "07:30"
    assert night["asleep_minutes"] == 330
    assert night["deep_minutes"] == 90
    assert night["minutes_to_fall_asleep"] == 15
    assert night["wakeups"] == 2
    assert night["sleep_score"] == 72
    assert night["heart_rate_min_bpm"] == 47
    assert night["breathing_rate_avg"] == 14
    # No snoring measured: nothing said about it.
    assert "snoring_minutes" not in night
    assert "apnea_hypopnea_index" not in night
    assert not any(k.startswith("_") for k in night)
    week = result["averages"]["last_7_days"]
    assert week["nights"] == 2
    assert week["asleep_minutes_avg"] == (420 + 330) / 2
    assert week["sleep_score_avg"] == 76
    # 23:30 and 00:30 average to midnight, not to noon.
    assert week["bedtime_avg"] == "00:00"
    assert [n["date"] for n in result["nights"]] == [
        (today() - timedelta(days=1)).isoformat(),
        today().isoformat(),
    ]
    sent = form(route.calls[0].request)
    assert sent["action"] == "getsummary"
    assert "sleep_score" in sent["data_fields"].split(",")


@respx.mock
async def test_a_late_night_reads_as_health_mate_shows_it(tmp_path, ctx):
    # A late night as Health Mate shows one: in bed 03:51 to 12:56,
    # 8h49 asleep, score 79, mostly light and REM sleep.
    respx.post(TOKEN_URL).mock(return_value=token())
    respx.post(SLEEP_URL).mock(
        return_value=ok(
            {
                "series": [
                    sleep(
                        1,
                        3,
                        51,
                        9 + 5 / 60,
                        total_sleep_time=(8 * 60 + 49) * 60,
                        total_timeinbed=(9 * 60 + 5) * 60,
                        lightsleepduration=300 * 60,
                        remsleepduration=160 * 60,
                        deepsleepduration=69 * 60,
                        sleep_score=79,
                    )
                ],
                "more": False,
            }
        )
    )
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_sleep"].handler({"days": 7}, ctx)

    night = result["last_night"]
    assert night["date"] == (today() - timedelta(days=1)).isoformat()
    assert (night["bedtime"], night["wake_time"]) == ("03:51", "12:56")
    assert night["asleep_minutes"] == 8 * 60 + 49
    assert night["in_bed_minutes"] == 9 * 60 + 5
    assert night["sleep_score"] == 79
    assert night["light_minutes"] + night["rem_minutes"] > 6 * night["deep_minutes"]
    assert result["period"]["nights"] == 1
    assert result["averages"]["last_7_days"]["bedtime_avg"] == "03:51"


@respx.mock
async def test_no_sleep_says_so(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    respx.post(SLEEP_URL).mock(return_value=ok({"series": []}))
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_sleep"].handler({}, ctx)

    assert result["nights"] == 0
    assert "Apple Health" in result["note"]


@respx.mock
async def test_sleep_is_asked_seven_days_at_a_time(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    route = respx.post(SLEEP_URL).mock(return_value=ok({"series": []}))
    async with httpx.AsyncClient() as http:
        await tools(http, tmp_path)["get_sleep"].handler({"days": 7}, ctx)

    windows = [(f["startdateymd"], f["enddateymd"]) for f in (form(c.request) for c in route.calls)]
    first = today() - timedelta(days=29)
    assert windows[0][0] == first.isoformat()
    assert windows[-1][1] == today().isoformat()
    for (_, end), (after, _) in zip(windows, windows[1:], strict=False):
        assert date.fromisoformat(after) == date.fromisoformat(end) + timedelta(days=1)
    for start, end in windows:
        assert (date.fromisoformat(end) - date.fromisoformat(start)).days < 7


def reading(days_ago, *measures):
    at = datetime.now(ZONE) - timedelta(days=days_ago)
    return {
        "date": int(at.timestamp()),
        "attrib": 0,
        "category": 1,
        "measures": [{"type": t, "value": v, "unit": u} for t, v, u in measures],
    }


@respx.mock
async def test_only_the_measures_the_devices_take_come_back(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    groups = [
        reading(20, (10, 125, 0), (9, 82, 0), (11, 70, 0)),
        reading(2, (10, 119, 0), (9, 78, 0)),
        reading(1, (54, 970, -1), (139, 0, 0)),
        reading(0, (123, 452, -1)),
    ]
    measures = respx.post(MEASURE_URL).mock(
        return_value=ok({"measuregrps": groups, "more": 0, "offset": 0})
    )
    ecg_at = int((datetime.now(ZONE) - timedelta(days=3)).timestamp())
    respx.post(HEART_URL).mock(
        return_value=ok(
            {
                "series": [
                    {"timestamp": ecg_at, "ecg": {"signalid": 9, "afib": 0}, "heart_rate": 66}
                ],
                "more": False,
            }
        )
    )
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_health_measures"].handler({}, ctx)

    assert ctx.account_read
    found = result["measures"]
    assert set(found) == {
        "systolic_mmhg",
        "diastolic_mmhg",
        "heart_rate_bpm",
        "spo2_percent",
        "afib_ppg",
        "vo2max_ml_min_kg",
    }
    assert found["systolic_mmhg"]["latest"] == 119
    assert found["systolic_mmhg"]["avg_7_days"] == 119
    assert found["systolic_mmhg"]["avg_30_days"] == 122
    assert (found["systolic_mmhg"]["min"], found["systolic_mmhg"]["max"]) == (119, 125)
    assert found["spo2_percent"]["latest"] == 97
    assert found["vo2max_ml_min_kg"]["latest"] == 45.2
    assert found["afib_ppg"]["latest"] == "no atrial fibrillation"
    assert result["ecg"]["recordings"] == 1
    assert result["ecg"]["latest"]["result"] == "no atrial fibrillation"
    assert result["ecg"]["latest"]["heart_rate_bpm"] == 66
    assert "unavailable" not in result
    sent = form(measures.calls[0].request)["meastypes"].split(",")
    assert {"9", "10", "54", "123", "139"} <= set(sent)


@respx.mock
async def test_no_measure_and_no_ecg_access_are_said_without_failing(tmp_path, ctx):
    respx.post(TOKEN_URL).mock(return_value=token())
    respx.post(MEASURE_URL).mock(return_value=ok({"measuregrps": [], "more": 0}))
    respx.post(HEART_URL).mock(return_value=httpx.Response(200, json={"status": 2554}))
    async with httpx.AsyncClient() as http:
        result = await tools(http, tmp_path)["get_health_measures"].handler({}, ctx)

    assert result["measures"] == {}
    assert "ecg" not in result
    assert "withings_login" in result["unavailable"]["ecg"]
    assert result["note"].startswith("No such measure")


def test_the_prompt_keeps_activity_and_sleep_out_of_the_briefing():
    tools = {"get_daily_activity", "get_sleep", "get_health_measures"}
    cfg = PromptConfig(assistant_name="Nova", language="en", timezone=TZ, tools=tools)
    prompt = " ".join(build_system_prompt(cfg, display="chat").split())
    rule = prompt[prompt.index("get_daily_activity") :][:1500]
    assert "get_sleep" in rule
    assert "Never bring them up unasked, nor in the briefing or the recap" in rule
    assert "shows once they sync" in rule
    assert "never as a diagnosis" in rule
