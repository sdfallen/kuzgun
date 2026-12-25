import AppKit
import FreefallClient
import FreefallCore
import SwiftUI

/// The first opening, on one page: the model, the two permissions macOS wants,
/// and who receives the screen. "Başla" is the consent `AppState.connect()`
/// waits for, so nothing is sent before it.
struct WelcomeView: View {
    @ObservedObject var state: AppState
    @StateObject var permissions = PermissionsModel()
    var openSettings: () -> Void = {}
    var done: () -> Void = {}

    private var modelReady: Bool { state.modelOffer == nil }

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            HStack(spacing: 14) {
                Image(nsImage: NSApp.applicationIconImage).resizable().frame(width: 56, height: 56).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Kuzgun").font(.system(size: 22, weight: .semibold))
                    Text("Sen yaz, o yapsın. Başlamadan üç küçük iş var.").font(T.body).foregroundStyle(P.ink2)
                }
            }
            VStack(spacing: 0) {
                row("Yapay zekâ", modelReady ? "Hazır: \(state.provider)" : modelNeeds, ok: modelReady) { modelActions }
                Divider()
                row("Ekranı görme", "Ne yaptığını görebilmesi için. Mac, izinden sonra Kuzgun'u yeniden açmanı isteyebilir.",
                    ok: permissions.screen) {
                    Button("İzin ver") { PermissionsModel.open("Privacy_ScreenCapture") }.buttonStyle(SecondaryButton())
                }
                Divider()
                row("Tıklama ve yazma", "Düğmelere basıp yazabilmesi için. Mac'te adı Erişilebilirlik.",
                    ok: permissions.accessibility) {
                    Button("İzin ver") { PermissionsModel.open("Privacy_Accessibility") }.buttonStyle(SecondaryButton())
                }
            }
            .background(RoundedRectangle(cornerRadius: Theme.Radius.card).fill(P.surface))
            .overlay(RoundedRectangle(cornerRadius: Theme.Radius.card).stroke(P.hairline, lineWidth: 1))
            if modelReady {  // who receives the screen depends on the model
                Text(whatIsSent).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                Spacer()
                Button("Anladım, başla") {
                    state.acceptDisclosure()
                    state.onboarded = true
                    done()
                }
                .buttonStyle(PrimaryButton())
                .keyboardShortcut(.defaultAction)
                .disabled(!modelReady)
                .opacity(modelReady ? 1 : 0.45)
            }
        }
        .padding(24)
        .frame(width: 520)
        .onAppear {
            permissions.poll()
            if state.chatgptSignIn == .unchecked { state.checkChatGPTPlan() }
        }
        .onDisappear { permissions.stopPolling() }
    }

    private var modelNeeds: String {
        switch state.chatgptSignIn {
        case .unchecked: return "Codex aranıyor…"
        case .missing: return "ChatGPT planınla çalışır. Bunun için Mac'inde Codex kurulu olmalı."
        case .chatgpt: return "ChatGPT planın hazır."
        default: return "ChatGPT planınla çalışır. Giriş, Codex'in açtığı sayfada yapılır."
        }
    }

    @ViewBuilder private var modelActions: some View {
        if case .waiting = state.chatgptSigningIn {
            HStack(spacing: 8) {
                ProgressView().controlSize(.small)
                Button("Vazgeç") { state.cancelChatGPTSignIn?() }.buttonStyle(LinkButton())
            }
        } else {
            VStack(alignment: .trailing, spacing: 6) {
                switch state.chatgptSignIn {
                case .unchecked:
                    ProgressView().controlSize(.small)
                case .missing:
                    Button("Codex'i kur") { NSWorkspace.shared.open(URL(string: "https://github.com/openai/codex")!) }
                        .buttonStyle(SecondaryButton())
                    Button("Tekrar bak") { state.checkChatGPTPlan() }.buttonStyle(LinkButton())
                case .chatgpt:
                    Button("Kullan") { state.setUseChatGPTPlan(true) }.buttonStyle(SecondaryButton())
                default:
                    Button("Giriş yap") { state.signInToChatGPT() }.buttonStyle(SecondaryButton())
                }
                Button("Başka model") { openSettings() }.buttonStyle(LinkButton())
            }
        }
    }

    /// The Turkish of `Disclosure.firstRun`: the same facts, the same companies.
    private var whatIsSent: String {
        let names = state.shownRecipients.joined(separator: ", ")
        if names.isEmpty {
            return "Kuzgun açıkken ekranını, sesini ve kullandığın programdaki yazıyı okur. Hepsi bu Mac'te kalır."
        }
        let memory = state.companion.memoryEnabled
            ? " Son işlerinle söylediğin tercihlerin kısa bir listesi de isteklerinle birlikte gider; liste bu Mac'te durur." : ""
        return "Kuzgun açıkken ekranını, sesini ve kullandığın programdaki yazıyı şuraya gönderir: \(names).\(memory)"
    }

    private func row<Actions: View>(_ title: String, _ detail: String, ok: Bool,
                                    @ViewBuilder actions: () -> Actions) -> some View {
        HStack(alignment: .center, spacing: 12) {
            Image(systemName: ok ? "checkmark.circle.fill" : "circle")
                .font(.system(size: 17))
                .foregroundStyle(ok ? P.landed : P.ink3)
                .accessibilityLabel(ok ? "Tamam" : "Bekliyor")
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(T.headline)
                Text(detail).font(T.callout).foregroundStyle(P.ink2).fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 12)
            if !ok { actions() }
        }
        .padding(14)
    }
}
