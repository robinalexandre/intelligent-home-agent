import Foundation
import Testing
@testable import HubCore

@Suite("clock, duration and French dates")
struct FormattersTests {
    let today = LocalDay("2026-11-27")!

    @Test func clockRoundsUp() {
        #expect([0, 59.2, 660, 3725].map(Formatters.clock) == ["0:00", "1:00", "11:00", "1:02:05"])
        #expect(Formatters.clock(-4) == "0:00")
        #expect(Formatters.clock(0.01) == "0:01")
        #expect(Formatters.clock(.infinity) == "0:00")
    }

    @Test func durationInWords() {
        #expect(Formatters.duration(45) == "45 s".nbsp)
        #expect(Formatters.duration(60) == "1 min".nbsp)
        #expect(Formatters.duration(90) == "1 min 30".nbsp)
        #expect(Formatters.duration(65) == "1 min 05".nbsp)
        #expect(Formatters.duration(42 * 60) == "42 min".nbsp)
        #expect(Formatters.duration(3600) == "1 h".nbsp)
        #expect(Formatters.duration(3900) == "1 h 05".nbsp)
        #expect(Formatters.duration(2 * 3600 + 30 * 60) == "2 h 30".nbsp)
        #expect(Formatters.duration(-5) == "0 s".nbsp)
        #expect(Formatters.duration(90) == "1\u{00A0}min\u{00A0}30")
    }

    @Test func timeOfDay() {
        #expect(Formatters.time(LocalTime("18:30")!) == "18 h 30".nbsp)
        #expect(Formatters.time(LocalTime("09:05")!) == "9 h 05".nbsp)
        #expect(Formatters.time(.midnight) == "0 h 00".nbsp)
    }

    @Test func dayTitles() {
        #expect(Formatters.dayTitle(today, today: today) == "Aujourd’hui")
        #expect(Formatters.dayTitle(LocalDay("2026-11-26")!, today: today) == "Hier")
        #expect(Formatters.dayTitle(LocalDay("2026-11-24")!, today: today) == "Mardi 24 novembre")
        #expect(Formatters.dayTitle(LocalDay("2027-01-01")!, today: today) == "Vendredi 1 janvier 2027")
        #expect(Formatters.dayTitle(LocalDay("2027-01-01")!, today: LocalDay("2027-03-01")!) == "Vendredi 1 janvier")
    }

    @Test func shortDays() {
        #expect(Formatters.shortDay(LocalDay("2026-11-24")!) == "mar. 24")
        #expect(Formatters.shortDay(LocalDay("2026-11-23")!, withMonth: true) == "lun. 23 nov.")
        #expect(Formatters.dayAndMonth(LocalDay("2026-11-17")!) == "17 nov.")
    }

    @Test func daysInASentence() {
        #expect(Formatters.onDay(today, today: today) == "aujourd’hui")
        #expect(Formatters.onDay(LocalDay("2026-11-26")!, today: today) == "hier")
        #expect(Formatters.onDay(LocalDay("2026-10-02")!, today: today) == "le 2 octobre")
        #expect(Formatters.onDay(LocalDay("2025-10-02")!, today: today) == "le 2 octobre 2025")
        #expect(Formatters.longDay(LocalDay("2026-12-20")!, today: today) == "20 décembre")
    }

    @Test("A night is named by its evening, in words")
    func nightTitles() {
        #expect(Formatters.nightTitle(LocalDay("2026-11-26")!, today: today) == "Cette nuit")
        #expect(Formatters.nightTitle(LocalDay("2026-11-25")!, today: today) == "Nuit de mercredi à jeudi")
        #expect(Formatters.nightTitle(LocalDay("2026-11-21")!, today: today) == "Nuit de samedi à dimanche")
        #expect(Formatters.nightTitle(LocalDay("2026-11-20")!, today: today) == "Nuit du 20 novembre")
        #expect(Formatters.nightTitle(LocalDay("2025-11-20")!, today: today) == "Nuit du 20 novembre 2025")
    }

    @Test func weekTitles() {
        #expect(Formatters.weekTitle(LocalDay("2026-11-23")!, today: today) == "Cette semaine")
        #expect(Formatters.weekTitle(LocalDay("2026-11-16")!, today: today) == "Semaine dernière")
        #expect(Formatters.weekTitle(LocalDay("2026-11-09")!, today: today) == "Semaine du 9 nov.")
    }

    @Test("A day or a week of another year shows the year")
    func otherYears() {
        #expect(Formatters.dayTitle(LocalDay("2025-11-28")!, today: today) == "Vendredi 28 novembre 2025")
        #expect(Formatters.weekTitle(LocalDay("2025-11-17")!, today: today) == "Semaine du 17 nov. 2025")
        #expect(Formatters.dayAndMonth(LocalDay("2025-11-17")!, today: today) == "17 nov. 2025")
        #expect(Formatters.dayAndMonth(LocalDay("2025-11-17")!) == "17 nov.")
        let newYear = LocalDay("2027-01-06")!
        #expect(Formatters.weekTitle(LocalDay("2026-12-28")!, today: newYear) == "Semaine dernière")
        #expect(Formatters.weekTitle(LocalDay("2026-12-21")!, today: newYear) == "Semaine du 21 déc. 2026")
        #expect(Formatters.dayTitle(LocalDay("2026-12-31")!, today: LocalDay("2027-01-01")!) == "Hier")
    }

    @Test func clockSurvivesAnyFiniteValue() {
        #expect(Formatters.clock(1e300) == Formatters.clock(1e9))
        #expect(Formatters.clock(Double(Int.max)) == "277777:46:40")
        #expect(Formatters.clock(-.infinity) == "0:00" && Formatters.clock(.nan) == "0:00")
    }
}
