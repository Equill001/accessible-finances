// Adapted from Accessibility Core mac/CoreSpeech.swift (MIT, same project family).
import AppKit
import AVFoundation

final class FinanceSpeech {
    private static let voiceKey = "FinancesReadingVoiceIdentifier"
    private static let systemVoice = "system"
    private let synthesizer = AVSpeechSynthesizer()

    var isSpeaking: Bool { synthesizer.isSpeaking }

    func authorize(then showStatus: @escaping (String) -> Void) {
        guard #available(macOS 14, *) else {
            showStatus(voiceStatus)
            return
        }
        AVSpeechSynthesizer.requestPersonalVoiceAuthorization { [weak self] _ in
            DispatchQueue.main.async {
                if let self { showStatus(self.voiceStatus) }
            }
        }
    }

    func chooseVoice(for window: NSWindow) {
        let voices = personalVoices
        let choices = NSPopUpButton(frame: .zero, pullsDown: false)
        choices.setAccessibilityLabel("Reading voice")
        choices.font = .boldSystemFont(ofSize: CGFloat(ArchiveAppearance.points()))
        choices.controlSize = .large
        choices.addItems(withTitles: ["Automatic • Prefer Personal Voice", "System Voice"])
        for voice in voices {
            choices.menu?.addItem(NSMenuItem(title: "\(voice.name) • \(voice.language)", action: nil, keyEquivalent: ""))
        }
        let widthLimit = (window.screen?.visibleFrame.width ?? 640) - 80
        choices.frame.size = NSSize(width: min(widthLimit, max(340, choices.fittingSize.width)),
                                    height: ceil(CGFloat(ArchiveAppearance.points()) * 1.7))

        let saved = UserDefaults.standard.string(forKey: Self.voiceKey)
        if saved == Self.systemVoice {
            choices.selectItem(at: 1)
        } else if let index = voices.firstIndex(where: { $0.identifier == saved }) {
            choices.selectItem(at: index + 2)
        } else if saved != nil {
            choices.selectItem(at: 1)
        }

        let alert = NSAlert()
        alert.messageText = "Reading Voice"
        alert.informativeText = voiceStatus
        alert.accessoryView = choices
        alert.addButton(withTitle: "Save Voice")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = choices
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else { return }
            switch choices.indexOfSelectedItem {
            case 0: UserDefaults.standard.removeObject(forKey: Self.voiceKey)
            case 1: UserDefaults.standard.set(Self.systemVoice, forKey: Self.voiceKey)
            case let index where voices.indices.contains(index - 2):
                UserDefaults.standard.set(voices[index - 2].identifier, forKey: Self.voiceKey)
            default: break
            }
        }
    }

    func speak(_ text: String) {
        guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { return }
        stop()
        let utterance = AVSpeechUtterance(string: text)
        let saved = UserDefaults.standard.string(forKey: Self.voiceKey)
        if let saved {
            if saved != Self.systemVoice {
                utterance.voice = personalVoices.first(where: { $0.identifier == saved })
            }
        } else {
            let voices = personalVoices
            let archiveVoice = UserDefaults(suiteName: "local.accessiblearchive.desktop")?
                .string(forKey: "ArchiveSelectedSpeechVoice")
            utterance.voice = voices.first(where: { $0.identifier == archiveVoice }) ?? voices.first
        }
        if utterance.voice == nil {
            utterance.voice = AVSpeechSynthesisVoice(language: AVSpeechSynthesisVoice.currentLanguageCode())
        }
        synthesizer.speak(utterance)
    }

    func stop() {
        synthesizer.stopSpeaking(at: .immediate)
    }

    private var personalVoices: [AVSpeechSynthesisVoice] {
        guard #available(macOS 14, *), AVSpeechSynthesizer.personalVoiceAuthorizationStatus == .authorized else {
            return []
        }
        return AVSpeechSynthesisVoice.speechVoices()
            .filter { $0.voiceTraits.contains(.isPersonalVoice) }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    private var voiceStatus: String {
        guard #available(macOS 14, *) else {
            return "Personal Voice requires macOS 14 or later. Accessible Finances can read with a system voice."
        }
        switch AVSpeechSynthesizer.personalVoiceAuthorizationStatus {
        case .authorized:
            let available = personalVoices
            if available.isEmpty {
                return "Accessible Finances has permission, but macOS has no Personal Voice available. Accessible Finances can read with a system voice."
            }
            if let saved = UserDefaults.standard.string(forKey: Self.voiceKey), saved != Self.systemVoice,
               !available.contains(where: { $0.identifier == saved }) {
                return "The saved Personal Voice is unavailable. Choose another reading voice or use the system voice."
            }
            return "Automatic uses Archive’s chosen Personal Voice if available. You can choose a different reading voice for Accessible Finances."
        case .denied:
            return "Accessible Finances does not have Personal Voice access. You can change access in System Settings → Accessibility → Personal Voice."
        case .unsupported:
            return "Personal Voice is unavailable on this Mac. Accessible Finances can read with a system voice."
        case .notDetermined:
            return "Choose Speech → Enable Personal Voice to ask macOS for access. Accessible Finances can read with a system voice."
        @unknown default:
            return "Personal Voice is unavailable. Accessible Finances can read with a system voice."
        }
    }
}
