"""A sample plugin using the live wind source and browser pace hooks."""

from datetime import timedelta


class Beacons:
    name = "Sample beacons"
    max_age = timedelta(minutes=45)

    async def nearest(self, lat, lon, radius_km, now):
        return None


class Pace:
    def applies(self, host):
        return host.endswith("shop.example")

    def request(self):
        raise NotImplementedError

    def block(self):
        pass

    def lift(self):
        pass

    def blocked_error(self):
        return RuntimeError("blocked")


def setup(ctx):
    ctx.live_wind_source(Beacons())
    ctx.browser_pace(Pace())
