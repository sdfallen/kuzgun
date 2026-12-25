import AppKit
import FreefallCore
import Testing
@testable import FreefallApp

/// Kuzgun's own first launch, which `--self-test` and the shots do not take
/// (they start from settings of their own).
@MainActor
private func firstLaunch(_ suite: String) throws -> (AppState, UserDefaults) {
    _ = NSApplication.shared
    let store = try #require(UserDefaults(suiteName: suite))
    store.removePersistentDomain(forName: suite)
    // Set, not registered: every UserDefaults of the process sees registered ones.
    for (key, value) in Kuzgun.firstSettings { store.set(value, forKey: key) }
    let state = AppState(store: store)
    state.keyIsSaved = { _ in false }
    state.chatgptSignIn = .missing  // never runs a Codex CLI
    state.agentAccounts = [.claude: .missing]  // nor any other
    return (state, store)
}

@MainActor
@Test func theFirstSettingsAskNothingAndReachTheBrainInTurkish() throws {
    let suite = "io.github.sdfallen.kuzgun.first-settings-tests"
    let (state, store) = try firstLaunch(suite)
    defer { store.removePersistentDomain(forName: suite) }
    #expect(!state.confirmRisky)
    #expect(state.brainArguments.suffix(2) == ["--stt-language", "tr"])
}

@MainActor
@Test func theClaudePlanIsReadyWithoutAKeyAndNamesAnthropic() throws {
    let suite = "io.github.sdfallen.kuzgun.claude-plan-tests"
    let (state, store) = try firstLaunch(suite)
    defer { store.removePersistentDomain(forName: suite) }
    state.useClaudePlan()
    #expect(state.providerSpec == "claude-cli:claude-haiku-5-5")
    #expect(state.modelOffer == nil)
    #expect(state.shownRecipients.contains("Anthropic"))
}

/// Choosing a model changes the page's height, and the window has to follow,
/// or the start button ends up outside it.
@MainActor
@Test func theWelcomeWindowFollowsItsPage() async throws {
    let suite = "io.github.sdfallen.kuzgun.welcome-tests"
    let (state, store) = try firstLaunch(suite)
    defer { store.removePersistentDomain(forName: suite) }
    state.provider = "Demo"
    state.model = "demo"
    let window = AppWindows.make("welcome", state: state)
    defer { window.orderOut(nil) }
    let view = try #require(window.contentViewController?.view)
    func settled() async throws -> CGFloat {
        for _ in 0..<50 {  // SwiftUI measures the new page on a later pass
            try await Task.sleep(for: .milliseconds(10))
            view.layoutSubtreeIfNeeded()
        }
        #expect(abs(view.frame.height - view.fittingSize.height) < 1)
        return view.frame.height
    }
    let choosing = try await settled()
    state.useClaudePlan()
    let ready = try await settled()
    #expect(choosing != ready)
}

/// "Başka model" on the welcome page and the menu open these.
@MainActor
@Test(arguments: ["settings", "history", "disclosure"])
func theOtherWindowsOpen(name: String) async throws {
    let suite = "io.github.sdfallen.kuzgun.windows-tests.\(name)"
    let (state, store) = try firstLaunch(suite)
    defer { store.removePersistentDomain(forName: suite) }
    let window = AppWindows.make(name, state: state)
    defer { window.orderOut(nil) }
    let view = try #require(window.contentViewController?.view)
    for _ in 0..<20 {
        try await Task.sleep(for: .milliseconds(10))
        view.layoutSubtreeIfNeeded()
    }
    #expect(view.frame.width > 200 && view.frame.height > 200)
}
