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

/// Once a model is chosen the page also says who receives the screen. The
/// window has to grow with it, or the start button ends up below its edge.
@MainActor
@Test func theWelcomeWindowGrowsWhenAModelIsChosen() async throws {
    let suite = "io.github.sdfallen.kuzgun.welcome-tests"
    let (state, store) = try firstLaunch(suite)
    defer { store.removePersistentDomain(forName: suite) }
    state.provider = "Demo"
    state.model = "demo"
    let window = AppWindows.make("welcome", state: state)
    defer { window.orderOut(nil) }
    let view = try #require(window.contentViewController?.view)
    view.layoutSubtreeIfNeeded()
    let before = view.frame.height
    state.provider = ChatGPTPlan.providerName
    #expect(state.modelOffer == nil)
    for _ in 0..<200 where view.frame.height <= before {
        try await Task.sleep(for: .milliseconds(10))
        view.layoutSubtreeIfNeeded()
    }
    #expect(view.frame.height > before)
    #expect(view.frame.height >= view.fittingSize.height)
}
