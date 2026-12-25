import AppKit
import FreefallClient
import FreefallCore
import SwiftUI

/// What is Kuzgun's own in the Mac app: its first settings, the pill at the
/// foot of the screen and the words that come up over it. The brain, the
/// capture and the hands underneath are Freefall's.
enum Kuzgun {
    /// Kuzgun does what it is told without asking again. Registered, never
    /// saved, so a choice the user makes in Settings still counts.
    /// Turkish like the app itself, whatever language the Mac is in.
    static let firstSettings: [String: Any] = ["confirmRisky": false, "voiceLanguage": "tr"]

    static let lettersPerSecond = 90.0

    /// Seconds a text stays once its last letter has come, so it can be read.
    static func readingTime(_ text: String) -> Double { min(90, max(4, Double(text.count) / 13 + 2)) }

    static let plate = Color(red: 0x21 / 255, green: 0x22 / 255, blue: 0x26 / 255)
}

/// A borderless panel that takes typing without making Kuzgun the active app:
/// the program the user was in stays in front, and tasks go to it.
final class PillPanel: NSPanel {
    /// The bottom left corner. The panel grows upwards from it.
    private var anchor = NSPoint.zero

    init(state: AppState) {
        super.init(contentRect: NSRect(x: 0, y: 0, width: PillView.width, height: 62),
                   styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        level = .floating
        isOpaque = false
        backgroundColor = .clear
        hasShadow = false
        hidesOnDeactivate = false
        isReleasedWhenClosed = false
        appearance = NSAppearance(named: .darkAqua)
        collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]
        setAccessibilityLabel("Kuzgun")
        let host = NSHostingController(rootView: PillView(
            state: state,
            hide: { [weak self] in self?.orderOut(nil) },
            giveKeysBack: { [weak self] in self?.giveKeysBack() }))
        host.sizingOptions = [.preferredContentSize]
        contentViewController = host
        NotificationCenter.default.addObserver(
            forName: NSWindow.didResizeNotification, object: self, queue: .main
        ) { [weak self] _ in
            MainActor.assumeIsolated {
                guard let self, self.frame.origin != self.anchor else { return }
                self.setFrameOrigin(self.anchor)
            }
        }
    }

    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }

    /// Centred at the foot of the screen the pointer is on, ready for typing.
    func open() {
        let pointer = NSEvent.mouseLocation
        if let area = (NSScreen.screens.first { $0.frame.contains(pointer) } ?? NSScreen.main)?.visibleFrame {
            anchor = NSPoint(x: (area.midX - PillView.width / 2).rounded(), y: area.minY)
            setFrameOrigin(anchor)
        }
        makeKeyAndOrderFront(nil)
    }

    /// The pill stays on the screen, but the keyboard belongs to the user's program again.
    func giveKeysBack() {
        orderOut(nil)
        orderFrontRegardless()
    }
}

struct PillView: View {
    /// A text on the screen. The time makes the same text twice two of them.
    struct Said: Equatable {
        let text: String
        let at = Date()
    }

    static let width: CGFloat = 480

    @ObservedObject var state: AppState
    var hide: () -> Void = {}
    var giveKeysBack: () -> Void = {}
    @ViewState private var said: Said?
    @ViewState private var hovering = false
    @FocusState private var typing: Bool

    init(state: AppState, said: String? = nil, hide: @escaping () -> Void = {}, giveKeysBack: @escaping () -> Void = {}) {
        self.state = state
        self.hide = hide
        self.giveKeysBack = giveKeysBack
        _said = State(initialValue: said.map { Said(text: $0) })
    }

    var body: some View {
        VStack(spacing: 10) {
            if let said {
                SaidView(said: said)
                    .onHover { hovering = $0 }
                    .transition(.opacity)
            }
            pill
        }
        .padding(EdgeInsets(top: 10, leading: 16, bottom: 18, trailing: 16))  // room for the shadow
        .frame(width: Self.width, alignment: .bottom)
        .onReceive(state.$answer) { text in
            guard let text, !text.isEmpty else { return }
            withAnimation(Theme.Motion.snappy) { said = Said(text: text) }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSWindow.didBecomeKeyNotification)) { note in
            if note.object is PillPanel { typing = true }
        }
        .task(id: said) {
            guard let now = said else { return }
            let writing = Double(now.text.count) / Kuzgun.lettersPerSecond
            try? await Task.sleep(for: .seconds(writing + Kuzgun.readingTime(now.text)))
            while hovering, !Task.isCancelled { try? await Task.sleep(for: .seconds(0.5)) }
            guard !Task.isCancelled else { return }
            withAnimation(.easeOut(duration: 0.35)) { said = nil }
        }
    }

    private var pill: some View {
        HStack(spacing: 8) {
            if let busy {
                ProgressView().controlSize(.small)
                Text(busy)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(.white.opacity(0.95))
                    .lineLimit(1)
                Spacer(minLength: 0)
                roundButton("stop.fill", size: 9, name: "Durdur") { state.stop() }
            } else {
                TextField("", text: $state.draft,
                          prompt: Text("Bilgisayarı kontrol et").foregroundColor(.white.opacity(0.62)), axis: .vertical)
                    .textFieldStyle(.plain)
                    .lineLimit(1...4)
                    .font(.system(size: 13, weight: .medium))
                    .foregroundStyle(.white.opacity(0.95))
                    .focused($typing)
                    .onSubmit(send)
                    .onExitCommand(perform: hide)
                    .accessibilityLabel("Kuzgun'a yaz")
                if !state.draft.isEmpty { roundButton("arrow.up", size: 12, name: "Gönder", action: send) }
            }
        }
        .padding(.leading, 14)
        .padding(.trailing, 5)
        .frame(width: 240)
        .frame(minHeight: 36)
        .background(RoundedRectangle(cornerRadius: 18, style: .continuous).fill(Kuzgun.plate.opacity(0.96)))
        .overlay(RoundedRectangle(cornerRadius: 18, style: .continuous).stroke(.white.opacity(0.23), lineWidth: 1))
        .shadow(color: .black.opacity(0.35), radius: 9, y: 4)
        .animation(Theme.Motion.snappy, value: busy)
    }

    private func roundButton(_ symbol: String, size: CGFloat, name: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            Image(systemName: symbol)
                .font(.system(size: size, weight: .bold))
                .foregroundStyle(Kuzgun.plate)
                .frame(width: 26, height: 26)
                .background(Circle().fill(.white.opacity(0.95)))
                .contentShape(Circle())
        }
        .buttonStyle(.plain)
        .help(name)
        .accessibilityLabel(name)
    }

    /// What Kuzgun is doing, nil while it waits for the user.
    private var busy: String? {
        if state.status == .connecting, !state.pendingText.isEmpty { return "Hazırlanıyor…" }
        guard state.status == .connected else { return nil }
        switch state.menuBarActivity.displayLabel {
        case .listening: return "Dinliyor…"
        case .thinking: return "Düşünüyor…"
        case .working, .waiting: return "Çalışıyor…"
        case .idle, .paused, .error, .done: return nil
        }
    }

    private func send() {
        guard !state.draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        withAnimation(Theme.Motion.snappy) { said = nil }
        giveKeysBack()  // before the task looks at the program in front
        state.ask(state.draft)
    }
}

/// White words on a black plate. The whole text takes its room at once, so no
/// line moves while the letters come up.
private struct SaidView: View {
    let said: PillView.Said
    @ViewState var whole = false

    var body: some View {
        Group {
            if said.text.count > 700 {
                ScrollView { words }.frame(height: 320)
            } else {
                words
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 11)
        .background(RoundedRectangle(cornerRadius: 16, style: .continuous).fill(.black.opacity(0.9)))
        .frame(maxWidth: 440)
        .task(id: said) {
            whole = Theme.Motion.reduce
            try? await Task.sleep(for: .seconds(Double(said.text.count) / Kuzgun.lettersPerSecond))
            if !Task.isCancelled { whole = true }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(said.text)
    }

    private var words: some View {
        TimelineView(.animation(paused: whole)) { now in
            let letters = whole ? said.text.count : Int(max(0, now.date.timeIntervalSince(said.at)) * Kuzgun.lettersPerSecond)
            (Text(said.text.prefix(letters)) + Text(said.text.dropFirst(letters)).foregroundColor(.clear))
                .font(.system(size: 15))
                .foregroundStyle(.white)
                .lineSpacing(3)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}
