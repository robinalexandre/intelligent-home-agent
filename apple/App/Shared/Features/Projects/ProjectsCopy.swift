import Foundation
import HubCore
import HubDesign

/// The words of Projects (`Projects.xcstrings`). The hub sends titles, notes, dates and states
/// only; every other word is the app's.
enum ProjectsCopy {
    static func string(_ key: String.LocalizationValue) -> String {
        String(localized: key, table: "Projects", bundle: Bundle.main.inAppLanguage, locale: .hub)
    }

    static func state(_ state: ProjectStepState) -> String {
        switch state {
        case .draft: string("projects.state.draft")
        case .validated: string("projects.state.validated")
        case .done: string("projects.state.done")
        }
    }

    static func symbol(_ state: ProjectStepState) -> String {
        switch state {
        case .draft: "circle.dashed"
        case .validated: "bell"
        case .done: "checkmark.circle.fill"
        }
    }

    /// "Thu, 18 Dec", with the hour when the step has one.
    static func day(_ step: ProjectStep) -> String {
        guard let day = LocalDay(step.day)?.noon(in: .current) else { return step.on }
        let text = day.formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).locale(.hub))
        return step.time.map { "\(text) · \($0)" } ?? text
    }

    static func day(_ iso: String) -> String {
        LocalDay(String(iso.prefix(10)))?.noon(in: .current)
            .formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).locale(.hub)) ?? iso
    }

    /// "Steps: 3 · Drafts: 1 · Reminders: 2" for a plan's row.
    static func counts(_ progress: PlanProgress) -> String {
        var parts = [string("projects.count.steps \(progress.steps)")]
        if progress.drafts > 0 { parts.append(string("projects.count.drafts \(progress.drafts)")) }
        if progress.validated > 0 { parts.append(string("projects.count.reminders \(progress.validated)")) }
        if progress.done > 0 { parts.append(string("projects.count.done \(progress.done)")) }
        return parts.joined(separator: " · ")
    }
}
