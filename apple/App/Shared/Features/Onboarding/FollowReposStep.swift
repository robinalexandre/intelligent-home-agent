import HubAPI
import HubCore
import HubDesign
import SwiftUI

// MARK: Tu codes ?

/// Whether onboarding offers to follow repositories, and the answer kept on this device.
@MainActor
enum ReposOnboarding {
    static let askedKey = "lineup.onboarding.repos-asked"

    static var wasAsked: Bool { DeviceSettingsStorage.defaults.bool(forKey: askedKey) }

    /// "Plus tard" or "Oui": the step is not shown again on this device.
    static func markAsked() { DeviceSettingsStorage.defaults.set(true, forKey: askedKey) }

    /// A hub at API level 4 whose dev activity is on, or can be turned on from here.
    static func isOffered(model: AppModel) async -> Bool {
        guard !wasAsked, !model.pairing.needsPairing else { return false }
        let client = model.repository.client
        guard let about = try? await client.send(Routes.Hub.about()) else { return false }
        model.capabilities.update(about)
        guard about.level >= 4 else { return false }
        if about.followsRepositories { return true }
        let features = try? await client.send(Routes.Features.list())
        return features?.features.first { $0.feature == .dev }?.switchable == true
    }

    /// Turns the dev activity on first when the hub has it off.
    static func turnDevOn(model: AppModel) async throws(APIError) {
        guard !model.capabilities.followsRepositories else { return }
        _ = try await FeatureSwitching.turn(HubFeature.dev.rawValue, on: true, model: model)
    }
}

/// "Tu codes ?": an optional step after pairing. "Oui" turns the dev activity on if it is off
/// and opens the followed repositories once the flow closes; "Plus tard" goes on. Both are
/// remembered on this device, and it all stays reachable from Pro and from Réglages.
struct FollowReposStep: View {
    /// `true` when the person wants their repositories' screen next.
    let answered: (Bool) -> Void

    @Environment(AppModel.self) private var model
    @State private var isWorking = false
    @State private var failure: String?

    var body: some View {
        OnboardingPage(step: 3, title: OnboardingCopy.string("onboarding.repos.title"),
                       detail: OnboardingCopy.string("onboarding.repos.detail")) {
            VStack(alignment: .leading, spacing: Spacing.xl) {
                point("folder.badge.gearshape", "onboarding.repos.providers")
                point("eye", "onboarding.repos.readonly")
                point("pause.circle", "onboarding.repos.later")
                if let failure {
                    Text(failure)
                        .font(.hub.rowContext)
                        .foregroundStyle(Color.hub.statusAttentionText)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        } actions: {
            OnboardingPrimaryButton(title: OnboardingCopy.string("onboarding.repos.yes"), isWorking: isWorking) {
                Task { await yes() }
            }
            .accessibilityIdentifier("onboarding.repos.yes")
            OnboardingSecondaryButton(title: OnboardingCopy.string("onboarding.repos.skip")) {
                ReposOnboarding.markAsked()
                answered(false)
            }
            .disabled(isWorking)
            .accessibilityIdentifier("onboarding.repos.skip")
        }
    }

    private func point(_ symbol: String, _ key: String) -> some View {
        HStack(alignment: .top, spacing: Spacing.l) {
            SymbolTile(symbol: symbol)
            VStack(alignment: .leading, spacing: Spacing.xxs) {
                Text(OnboardingCopy.string(key)).font(.hub.cardTitle)
                Text(OnboardingCopy.string("\(key).detail"))
                    .font(.hub.rowContext)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func yes() async {
        isWorking = true
        failure = nil
        defer { isWorking = false }
        do throws(APIError) {
            try await ReposOnboarding.turnDevOn(model: model)
        } catch {
            failure = OnboardingCopy.string("onboarding.repos.failed")
            return
        }
        ReposOnboarding.markAsked()
        answered(true)
    }
}
