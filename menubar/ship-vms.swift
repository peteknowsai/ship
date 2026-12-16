// ship-vms: Pete's graphical menu bar watcher for his Mac VMs (mac-vm.sh).
// Shows a crisp template icon with an emerald corner dot whenever an agent is working on
// Agent Mac (pete-mac: agent-chrome tabs or my-mac commands) or QA Sandbox (ship-mac-1).
// Clicking opens a native popover with 16:10 live screen previews, a safe read-only Watch
// window (with Pin on top), and one-click Take Over into Lume's 60 fps native window.
//   ship-vms [<mac-vm.sh>]   run it (launchd does, from md.cells.ship-vms.plist)
//   ship-vms --selftest      verify status parsing, agent tab filtering, and active VM counting
import AppKit
import SwiftUI

struct Slot: Equatable, Identifiable {
  let n: String
  let repo: String
  let lastUsed: String?
  let title: String
  let held: Bool
  var id: String { n }
}

struct AgentTab: Equatable {
  let host: String
  let title: String
  let url: String
}

// "slot 1: /Users/pete/Projects/.worktrees/cells-app/fix-x, last used 3 min ago"
//   -> "1  cells-app/fix-x · 3 min ago"; "slot 2: free" -> "2  free"
func parse(_ line: Substring) -> Slot? {
  guard line.hasPrefix("slot "), let colon = line.firstIndex(of: ":") else { return nil }
  let n = String(line[line.index(line.startIndex, offsetBy: 5)..<colon])
  let rest = line[line.index(after: colon)...].trimmingCharacters(in: .whitespaces)
  if rest == "free" { return Slot(n: n, repo: "", lastUsed: nil, title: "\(n)  free", held: false) }
  let parts = rest.components(separatedBy: ", last used ")
  let tree = parts[0].split(separator: "/").suffix(2).joined(separator: "/")
  let used = parts.count > 1 ? parts[1] : nil
  return Slot(n: n, repo: tree, lastUsed: used,
              title: "\(n)  \(tree)" + (used.map { " · \($0)" } ?? ""), held: true)
}

// "mine: running" -> "running"; "mine: " -> "" (not made yet); no line -> nil (status failed)
func mineState(_ lines: [Substring]) -> String? {
  lines.first { $0.hasPrefix("mine:") }.map { $0.dropFirst(5).trimmingCharacters(in: .whitespaces) }
}

// Parse Chrome DevTools /json/list into real web pages an agent has open (skipping chrome://, blank, iframes).
func parseAgentTabs(_ data: Data) -> [AgentTab] {
  struct RawTarget: Decodable {
    let type: String?
    let title: String?
    let url: String?
  }
  guard let items = try? JSONDecoder().decode([RawTarget].self, from: data) else { return [] }
  return items.compactMap { item in
    guard item.type == "page", let urlStr = item.url, !urlStr.isEmpty else { return nil }
    let low = urlStr.lowercased()
    if low.hasPrefix("chrome://") || low.hasPrefix("chrome-untrusted://") ||
       low.hasPrefix("devtools://") || low == "about:blank" { return nil }
    let host = (URL(string: urlStr)?.host ?? urlStr).replacingOccurrences(of: "^www\\.", with: "", options: .regularExpression)
    return AgentTab(host: host, title: item.title ?? host, url: urlStr)
  }
}

func uniqueHosts(_ tabs: [AgentTab], limit: Int = 2) -> (shown: [String], extra: Int) {
  var seen = Set<String>()
  var ordered: [String] = []
  for tab in tabs where seen.insert(tab.host).inserted {
    ordered.append(tab.host)
  }
  let shown = Array(ordered.prefix(limit))
  return (shown, max(0, ordered.count - shown.count))
}

func activeVMCount(slots: [Slot], mineRunning: Bool, agentTabs: [AgentTab], mineUsedRecently: Bool) -> Int {
  let shipBusy = slots.filter(\.held).count
  let mineBusy = (mineRunning && (!agentTabs.isEmpty || mineUsedRecently)) ? 1 : 0
  return shipBusy + mineBusy
}

func activitySummary(agentTabs: [AgentTab], mineUsedRecently: Bool) -> String {
  if !agentTabs.isEmpty {
    let hosts = uniqueHosts(agentTabs, limit: 2)
    let tabWord = agentTabs.count == 1 ? "1 tab" : "\(agentTabs.count) tabs"
    let suffix = hosts.extra > 0 ? " +\(hosts.extra)" : ""
    return "\(tabWord) · \(hosts.shown.joined(separator: ", "))\(suffix)"
  }
  if mineUsedRecently { return "Using Mac apps" }
  return "No active tabs"
}

func sandboxDisplayName(for slot: Slot, totalSlots: Int) -> String {
  totalSlots > 1 ? "QA Sandbox \(slot.n)" : "QA Sandbox"
}

if CommandLine.arguments.contains("--selftest") {
  let cases: [(Substring, Slot?)] = [
    ("slot 1: /Users/pete/Projects/.worktrees/cells-app/fix-x, last used 3 min ago",
     Slot(n: "1", repo: "cells-app/fix-x", lastUsed: "3 min ago", title: "1  cells-app/fix-x · 3 min ago", held: true)),
    ("slot 2: free", Slot(n: "2", repo: "", lastUsed: nil, title: "2  free", held: false)),
    ("no slot '7'", nil),
    ("mine: running", nil),
  ]
  for (line, want) in cases where parse(line) != want {
    print("FAIL \(line): got \(String(describing: parse(line)))"); exit(1)
  }
  for (lines, want) in [(["slot 1: free", "mine: running"], "running"), (["mine: "], ""), (["slot 1: free"], nil)]
  where mineState(lines.map { Substring($0) }) != want {
    print("FAIL mine state of \(lines)"); exit(1)
  }
  let cdpSample = Data("""
  [
    {"type":"page","title":"New Tab","url":"chrome://newtab/"},
    {"type":"iframe","title":"turnstile","url":"https://challenges.cloudflare.com/x"},
    {"type":"page","title":"Cloudflare","url":"https://dash.cloudflare.com/workers"},
    {"type":"page","title":"OpenAI","url":"https://www.platform.openai.com/settings"},
    {"type":"page","title":"OpenAI 2","url":"https://platform.openai.com/plugins"},
    {"type":"service_worker","title":"sw","url":"https://dash.cloudflare.com/sw.js"}
  ]
  """.utf8)
  let tabs = parseAgentTabs(cdpSample)
  guard tabs.count == 3, tabs[0].host == "dash.cloudflare.com", tabs[1].host == "platform.openai.com" else {
    print("FAIL parseAgentTabs: got \(tabs)"); exit(1)
  }
  let summary = activitySummary(agentTabs: tabs, mineUsedRecently: false)
  guard summary == "3 tabs · dash.cloudflare.com, platform.openai.com" else {
    print("FAIL activitySummary: got '\(summary)'"); exit(1)
  }
  let heldSlot = Slot(n: "1", repo: "cells-app/fix-x", lastUsed: "1 min ago", title: "1  cells-app/fix-x · 1 min ago", held: true)
  let freeSlot = Slot(n: "1", repo: "", lastUsed: nil, title: "1  free", held: false)
  guard sandboxDisplayName(for: freeSlot, totalSlots: 1) == "QA Sandbox",
        sandboxDisplayName(for: heldSlot, totalSlots: 2) == "QA Sandbox 1" else {
    print("FAIL sandboxDisplayName"); exit(1)
  }
  guard activeVMCount(slots: [freeSlot], mineRunning: true, agentTabs: [], mineUsedRecently: false) == 0,
        activeVMCount(slots: [freeSlot], mineRunning: true, agentTabs: tabs, mineUsedRecently: false) == 1,
        activeVMCount(slots: [freeSlot], mineRunning: true, agentTabs: [], mineUsedRecently: true) == 1,
        activeVMCount(slots: [freeSlot], mineRunning: false, agentTabs: tabs, mineUsedRecently: true) == 0,
        activeVMCount(slots: [heldSlot], mineRunning: true, agentTabs: tabs, mineUsedRecently: false) == 2 else {
    print("FAIL activeVMCount"); exit(1)
  }
  print("ship-vms selftest ok"); exit(0)
}

let script = CommandLine.arguments.dropFirst().first
  ?? NSHomeDirectory() + "/Projects/ship/plugins/ship/skills/pipeline/scripts/mac-vm.sh"
let shipMacDir = ProcessInfo.processInfo.environment["SHIP_MAC_DIR"]
  ?? NSHomeDirectory() + "/.config/ship-mac"

func runProcess(_ args: [String], timeout: Double) -> (ok: Bool, data: Data) {
  let p = Process(), outPipe = Pipe(), errPipe = Pipe()
  p.executableURL = URL(fileURLWithPath: "/bin/bash")
  p.arguments = [script] + args
  p.standardOutput = outPipe
  p.standardError = errPipe
  do { try p.run() } catch { return (false, Data("\(error)".utf8)) }
  final class Box: @unchecked Sendable { var out = Data(); var err = Data() }
  let box = Box(), done = DispatchSemaphore(value: 0)
  DispatchQueue.global().async {
    let g = DispatchGroup()
    g.enter()
    DispatchQueue.global().async {
      box.err = errPipe.fileHandleForReading.readDataToEndOfFile()
      g.leave()
    }
    box.out = outPipe.fileHandleForReading.readDataToEndOfFile()
    g.wait()
    p.waitUntilExit()
    done.signal()
  }
  if done.wait(timeout: .now() + timeout) == .timedOut {
    p.terminate()
    return (false, Data("no answer in \(Int(timeout)) s".utf8))
  }
  let ok = p.terminationStatus == 0
  return (ok, ok ? box.out : (box.err.isEmpty ? box.out : box.err))
}

func vm(_ args: [String], timeout: Double = 5) -> (ok: Bool, out: String) {
  let r = runProcess(args, timeout: timeout)
  return (r.ok, String(decoding: r.data, as: UTF8.self))
}

func fetchFrame(_ target: String, timeout: Double = 4) -> NSImage? {
  let r = runProcess(["frame", target], timeout: timeout)
  guard r.ok, !r.data.isEmpty else { return nil }
  return NSImage(data: r.data)
}

func fetchAgentTabsSync() -> [AgentTab] {
  guard let url = URL(string: "http://127.0.0.1:9333/json/list") else { return [] }
  let sem = DispatchSemaphore(value: 0)
  final class Box: @unchecked Sendable { var tabs: [AgentTab] = [] }
  let box = Box()
  var req = URLRequest(url: url, timeoutInterval: 1.5)
  req.cachePolicy = .reloadIgnoringLocalCacheData
  URLSession.shared.dataTask(with: req) { data, _, _ in
    if let data { box.tabs = parseAgentTabs(data) }
    sem.signal()
  }.resume()
  _ = sem.wait(timeout: .now() + 1.8)
  return box.tabs
}

func isMineUsedRecently(within seconds: TimeInterval = 45) -> Bool {
  let path = shipMacDir + "/mine.used"
  guard let attrs = try? FileManager.default.attributesOfItem(atPath: path),
        let mtime = attrs[.modificationDate] as? Date else { return false }
  return Date().timeIntervalSince(mtime) < seconds
}

@MainActor
final class VMModel: ObservableObject {
  @Published var slots: [Slot] = []
  @Published var mine: String? = nil
  @Published var agentTabs: [AgentTab] = []
  @Published var mineUsedRecently = false
  @Published var mineBusy: String? = nil
  @Published var thumbnails: [String: NSImage] = [:]
  @Published var errorMessage: String? = nil

  var onBadgeChange: ((Int) -> Void)?
  var onOpenWatch: ((String) -> Void)?
  var onCloseWatch: ((String) -> Void)?
  var onClosePopover: (() -> Void)?
  var onAlert: ((String, String) -> Void)?

  private var polling = false
  private var thumbBusy = Set<String>()
  private var thumbTimer: Timer?

  var mineRunning: Bool { mine == "running" }
  var mineActive: Bool { mineRunning && (!agentTabs.isEmpty || mineUsedRecently) }
  var activeCount: Int {
    activeVMCount(slots: slots, mineRunning: mineRunning, agentTabs: agentTabs, mineUsedRecently: mineUsedRecently)
  }

  func start() {
    refresh()
    Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
      Task { @MainActor in self?.refresh() }
    }
  }

  func refresh() {
    guard !polling else { return }
    polling = true
    DispatchQueue.global(qos: .utility).async { [weak self] in
      let lines = vm(["status"]).out.split(separator: "\n")
      let parsedSlots = lines.compactMap(parse)
      let parsedMine = mineState(lines)
      let tabs = parsedMine == "running" ? fetchAgentTabsSync() : []
      let usedRecent = parsedMine == "running" ? isMineUsedRecently() : false
      Task { @MainActor in
        guard let self else { return }
        self.slots = parsedSlots
        self.mine = parsedMine
        self.agentTabs = tabs
        self.mineUsedRecently = usedRecent
        self.polling = false
        self.onBadgeChange?(self.activeCount)
      }
    }
  }

  func setPopoverOpen(_ open: Bool) {
    thumbTimer?.invalidate()
    thumbTimer = nil
    if open {
      refresh()
      captureVisibleThumbnails()
      thumbTimer = Timer.scheduledTimer(withTimeInterval: 2.2, repeats: true) { [weak self] _ in
        Task { @MainActor in self?.captureVisibleThumbnails() }
      }
    }
  }

  func captureVisibleThumbnails() {
    if mineRunning { captureThumbnail("mine") }
    for slot in slots where slot.held { captureThumbnail(slot.n) }
  }

  private func captureThumbnail(_ target: String) {
    guard !thumbBusy.contains(target) else { return }
    thumbBusy.insert(target)
    DispatchQueue.global(qos: .utility).async { [weak self] in
      let img = fetchFrame(target, timeout: 3.5)
      Task { @MainActor in
        guard let self else { return }
        self.thumbBusy.remove(target)
        if let img { self.thumbnails[target] = img }
      }
    }
  }

  func watch(_ target: String) {
    onClosePopover?()
    onOpenWatch?(target)
  }

  func takeOver(_ target: String) {
    onClosePopover?()
    onCloseWatch?(target)
    runAction(["view", target], timeout: 30)
  }

  func startMine() {
    runAction(["mine", "up"], timeout: 900, doing: "Starting…")
  }

  func stopMine() {
    onCloseWatch?("mine")
    runAction(["mine", "down"], timeout: 240, doing: "Shutting down…")
  }

  func label(for target: String) -> (name: String, activeText: String, running: Bool) {
    if target == "mine" {
      return ("Agent Mac", activitySummary(agentTabs: agentTabs, mineUsedRecently: mineUsedRecently), mineRunning)
    }
    if let slot = slots.first(where: { $0.n == target }) {
      let name = sandboxDisplayName(for: slot, totalSlots: slots.count)
      if slot.held {
        let sub = slot.repo + (slot.lastUsed.map { " · \($0)" } ?? "")
        return (name, sub, true)
      }
      return (name, "Ready", false)
    }
    return ("QA Sandbox", "Ready", false)
  }

  private func runAction(_ args: [String], timeout: Double, doing: String? = nil) {
    if let doing { mineBusy = doing }
    errorMessage = nil
    DispatchQueue.global(qos: .userInitiated).async { [weak self] in
      let r = vm(args, timeout: timeout)
      Task { @MainActor in
        guard let self else { return }
        if doing != nil { self.mineBusy = nil }
        if !r.ok {
          let title = "mac-vm.sh \(args.joined(separator: " ")) failed"
          let detail = r.out.trimmingCharacters(in: .whitespacesAndNewlines)
          self.errorMessage = "\(title): \(detail)"
          self.onAlert?(title, detail)
        }
        self.refresh()
      }
    }
  }
}

// MARK: - Popover UI

struct PopoverView: View {
  @ObservedObject var model: VMModel
  let onQuit: () -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Virtual Macs")
          .font(.system(size: 12, weight: .semibold))
          .foregroundStyle(.secondary)
        Spacer()
        Button {
          model.refresh()
          model.captureVisibleThumbnails()
        } label: {
          Image(systemName: "arrow.clockwise")
            .font(.system(size: 11, weight: .medium))
        }
        .buttonStyle(.plain)
        .foregroundStyle(.secondary)
        .help("Refresh VM status and screen previews")
      }
      .padding(.horizontal, 2)

      if let err = model.errorMessage {
        HStack(alignment: .top, spacing: 6) {
          Image(systemName: "exclamationmark.triangle.fill")
            .foregroundStyle(.orange)
            .font(.system(size: 11))
            .padding(.top, 1)
          Text(err)
            .font(.system(size: 11))
            .lineLimit(3)
          Spacer(minLength: 4)
          Button { model.errorMessage = nil } label: {
            Image(systemName: "xmark").font(.system(size: 10, weight: .semibold))
          }
          .buttonStyle(.plain)
          .foregroundStyle(.secondary)
        }
        .padding(8)
        .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
      }

      // Agent Mac (pete-mac)
      VStack(alignment: .leading, spacing: 8) {
        if model.mineRunning && model.mineBusy == nil {
          ScreenPreviewCard(image: model.thumbnails["mine"], onTap: { model.watch("mine") })
        }

        HStack(alignment: .center, spacing: 8) {
          VStack(alignment: .leading, spacing: 2) {
            Text("Agent Mac")
              .font(.system(size: 13, weight: .semibold))
              .help("Persistent VM (pete-mac) running Chrome and Mac apps for your agents")
            if let busy = model.mineBusy {
              HStack(spacing: 5) {
                ProgressView().controlSize(.mini)
                Text(busy).font(.system(size: 11)).foregroundStyle(.secondary)
              }
            } else if model.mineRunning {
              Text(activitySummary(agentTabs: model.agentTabs, mineUsedRecently: model.mineUsedRecently))
                .font(.system(size: 11))
                .foregroundStyle(model.mineActive ? .primary : .secondary)
                .lineLimit(1)
                .truncationMode(.tail)
            } else {
              Text("Chrome & Mac apps")
                .font(.system(size: 11))
                .foregroundStyle(.secondary)
            }
          }
          Spacer(minLength: 6)
          mineStatusPill
        }

        if model.mineBusy == nil {
          if model.mineRunning {
            HStack(spacing: 6) {
              Button { model.watch("mine") } label: {
                Label("Watch", systemImage: "eye")
                  .frame(maxWidth: .infinity)
              }
              .buttonStyle(.borderedProminent)
              .controlSize(.regular)

              Button { model.takeOver("mine") } label: {
                Label("Take Over", systemImage: "cursorarrow.click.2")
                  .frame(maxWidth: .infinity)
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)

              Button { model.stopMine() } label: {
                Image(systemName: "power")
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)
              .help("Shut down Agent Mac cleanly (do this before restarting your Mac)")
            }
          } else {
            Button { model.startMine() } label: {
              Text(model.mine == "" ? "Start Agent Mac (first run creates it)" : "Start Agent Mac")
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.regular)
          }
        }
      }
      .padding(10)
      .background(Color.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 10))
      .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))

      // QA Sandbox (ship-mac-1): quiet single row when ready, full live card when testing
      ForEach(model.slots) { slot in
        let sandboxName = sandboxDisplayName(for: slot, totalSlots: model.slots.count)
        if slot.held {
          VStack(alignment: .leading, spacing: 8) {
            ScreenPreviewCard(image: model.thumbnails[slot.n], onTap: { model.watch(slot.n) })

            HStack(alignment: .center, spacing: 8) {
              VStack(alignment: .leading, spacing: 2) {
                Text(sandboxName)
                  .font(.system(size: 13, weight: .semibold))
                  .help("Clean throwaway macOS clone (ship-mac-\(slot.n))")
                Text(slot.repo + (slot.lastUsed.map { " · \($0)" } ?? ""))
                  .font(.system(size: 11))
                  .foregroundStyle(.secondary)
                  .lineLimit(1)
                  .truncationMode(.middle)
              }
              Spacer(minLength: 6)
              StatusBadge(label: "Testing", color: .green)
            }

            HStack(spacing: 6) {
              Button { model.watch(slot.n) } label: {
                Label("Watch", systemImage: "eye").frame(maxWidth: .infinity)
              }
              .buttonStyle(.borderedProminent)
              .controlSize(.regular)

              Button { model.takeOver(slot.n) } label: {
                Label("Take Over", systemImage: "cursorarrow.click.2").frame(maxWidth: .infinity)
              }
              .buttonStyle(.bordered)
              .controlSize(.regular)
            }
          }
          .padding(10)
          .background(Color.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 10))
          .overlay(RoundedRectangle(cornerRadius: 10).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
        } else {
          HStack {
            Text(sandboxName)
              .font(.system(size: 12.5, weight: .medium))
              .help("Clean throwaway macOS clone for automated QA (ship-mac-\(slot.n))")
            Spacer()
            Text("Ready")
              .font(.system(size: 11, weight: .medium))
              .foregroundStyle(.secondary)
          }
          .padding(.horizontal, 11)
          .padding(.vertical, 8)
          .background(Color.primary.opacity(0.03), in: RoundedRectangle(cornerRadius: 8))
          .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.primary.opacity(0.07), lineWidth: 1))
        }
      }

      if model.slots.isEmpty && model.mine == nil {
        Text("mac-vm.sh status returned nothing")
          .font(.system(size: 11))
          .foregroundStyle(.secondary)
      }

      HStack {
        Spacer()
        Button("Quit", action: onQuit)
          .buttonStyle(.plain)
          .font(.system(size: 11, weight: .medium))
          .foregroundStyle(.secondary)
          .keyboardShortcut("q", modifiers: .command)
      }
      .padding(.top, 2)
      .padding(.horizontal, 2)
    }
    .padding(12)
    .frame(width: 328)
  }

  @ViewBuilder
  private var mineStatusPill: some View {
    if let busy = model.mineBusy {
      StatusBadge(label: busy, color: .orange)
    } else if model.mineActive {
      StatusBadge(label: "Working", color: .green)
    } else if model.mineRunning {
      StatusBadge(label: "Idle", color: .secondary)
    } else {
      StatusBadge(label: "Off", color: .secondary)
    }
  }
}

struct StatusBadge: View {
  let label: String
  let color: Color

  var body: some View {
    HStack(spacing: 4) {
      if color == .green || color == .orange {
        Circle().fill(color).frame(width: 6, height: 6)
      }
      Text(label)
        .font(.system(size: 11, weight: .medium))
        .foregroundStyle(color == .secondary ? .secondary : color)
    }
    .padding(.horizontal, 7)
    .padding(.vertical, 2.5)
    .background((color == .secondary ? Color.primary.opacity(0.06) : color.opacity(0.14)),
                in: RoundedRectangle(cornerRadius: 5))
  }
}

struct ScreenPreviewCard: View {
  let image: NSImage?
  let onTap: () -> Void
  @State private var hovered = false

  var body: some View {
    ZStack {
      Color.black.opacity(0.88)
      if let image {
        Image(nsImage: image)
          .resizable()
          .aspectRatio(contentMode: .fill)
      } else {
        HStack(spacing: 6) {
          ProgressView().controlSize(.small)
          Text("Loading screen…")
            .font(.system(size: 11))
            .foregroundStyle(.secondary)
        }
      }
      if hovered {
        Color.black.opacity(0.28)
        Label("Watch live", systemImage: "eye")
          .font(.system(size: 12, weight: .semibold))
          .foregroundStyle(.white)
          .padding(.horizontal, 10)
          .padding(.vertical, 5)
          .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 7))
      }
    }
    .aspectRatio(16.0 / 10.0, contentMode: .fit)
    .clipShape(RoundedRectangle(cornerRadius: 7))
    .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
    .contentShape(Rectangle())
    .onHover { hovered = $0 }
    .onTapGesture(perform: onTap)
  }
}

// MARK: - Read-Only Watch Window

@MainActor
final class WatchState: ObservableObject {
  @Published var image: NSImage?
  @Published var pinned = false
  @Published var showReadOnlyHint = false
  @Published var reconnecting = false
  private var hintTask: Task<Void, Never>?

  func flashHint() {
    showReadOnlyHint = true
    hintTask?.cancel()
    hintTask = Task {
      try? await Task.sleep(nanoseconds: 2_400_000_000)
      if !Task.isCancelled { showReadOnlyHint = false }
    }
  }
}

struct WatchView: View {
  let target: String
  @ObservedObject var model: VMModel
  @ObservedObject var state: WatchState
  let onTogglePin: () -> Void
  let onTakeOver: () -> Void

  var body: some View {
    let info = model.label(for: target)
    VStack(spacing: 0) {
      HStack(spacing: 10) {
        Text(info.name)
          .font(.system(size: 13, weight: .semibold))
        StatusBadge(label: state.reconnecting ? "Reconnecting…" : "Watching", color: state.reconnecting ? .orange : .green)
        Text(info.activeText)
          .font(.system(size: 11.5))
          .foregroundStyle(.secondary)
          .lineLimit(1)
          .truncationMode(.tail)
        Spacer()
        Button(action: onTogglePin) {
          Label(state.pinned ? "Pinned" : "Pin on top", systemImage: state.pinned ? "pin.fill" : "pin")
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        .tint(state.pinned ? .accentColor : nil)

        Button(action: onTakeOver) {
          Label("Take Over", systemImage: "cursorarrow.click.2")
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.small)
      }
      .padding(.horizontal, 12)
      .padding(.vertical, 8)
      .background(.bar)

      Divider()

      ZStack(alignment: .bottom) {
        Color.black
        if !info.running {
          VStack(spacing: 8) {
            Image(systemName: "desktopcomputer")
              .font(.system(size: 28))
              .foregroundStyle(.secondary)
            Text("\(info.name) is off")
              .font(.system(size: 13))
              .foregroundStyle(.secondary)
          }
        } else if let img = state.image {
          Image(nsImage: img)
            .resizable()
            .aspectRatio(contentMode: .fit)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        } else {
          VStack(spacing: 8) {
            ProgressView()
            Text("Connecting live stream…")
              .font(.system(size: 12))
              .foregroundStyle(.secondary)
          }
        }

        if state.showReadOnlyHint {
          Text("Read-only view — click Take Over to control \(info.name)")
            .font(.system(size: 12, weight: .medium))
            .foregroundStyle(.white)
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Color.black.opacity(0.8), in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.white.opacity(0.16), lineWidth: 1))
            .padding(.bottom, 16)
            .transition(.opacity)
        }
      }
      .contentShape(Rectangle())
      .onTapGesture { state.flashHint() }
    }
    .frame(minWidth: 560, minHeight: 390)
  }
}

@MainActor
final class WatchWindowController: NSWindowController, NSWindowDelegate {
  let target: String
  private let model: VMModel
  private let state = WatchState()
  private var streamTask: Task<Void, Never>?
  var onClose: ((String) -> Void)?

  init(target: String, model: VMModel) {
    self.target = target
    self.model = model
    if let cached = model.thumbnails[target] { state.image = cached }
    let win = NSWindow(
      contentRect: NSRect(x: 0, y: 0, width: 960, height: 636),
      styleMask: [.titled, .closable, .miniaturizable, .resizable],
      backing: .buffered,
      defer: false
    )
    let info = model.label(for: target)
    win.title = "\(info.name) — Watch"
    win.center()
    win.isReleasedWhenClosed = false
    super.init(window: win)
    win.delegate = self

    let view = WatchView(
      target: target,
      model: model,
      state: state,
      onTogglePin: { [weak self] in self?.togglePin() },
      onTakeOver: { [weak self] in self?.model.takeOver(target) }
    )
    win.contentViewController = NSHostingController(rootView: view)
    startStreaming()
  }

  required init?(coder: NSCoder) { fatalError() }

  private func togglePin() {
    state.pinned.toggle()
    window?.level = state.pinned ? .floating : .normal
  }

  private func startStreaming() {
    let tgt = target
    streamTask = Task.detached(priority: .userInitiated) { [weak self] in
      while !Task.isCancelled {
        let running = await MainActor.run { [weak self] in self?.model.label(for: tgt).running ?? false }
        guard running else {
          try? await Task.sleep(nanoseconds: 1_000_000_000)
          continue
        }
        let img = fetchFrame(tgt, timeout: 4)
        await MainActor.run { [weak self] in
          guard let self else { return }
          if let img {
            self.state.image = img
            self.model.thumbnails[tgt] = img
            self.state.reconnecting = false
          } else {
            self.state.reconnecting = true
          }
        }
        try? await Task.sleep(nanoseconds: img == nil ? 1_000_000_000 : 80_000_000)
      }
    }
  }

  func stopStreaming() {
    streamTask?.cancel()
    streamTask = nil
  }

  func windowWillClose(_ notification: Notification) {
    stopStreaming()
    onClose?(target)
  }
}

// MARK: - Menu Bar App Delegate

@MainActor
final class MenuBarApp: NSObject, NSApplicationDelegate, NSPopoverDelegate {
  let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
  let popover = NSPopover()
  let model = VMModel()
  var watchWindows: [String: WatchWindowController] = [:]
  private let activeDot = CALayer()

  func applicationDidFinishLaunching(_ note: Notification) {
    popover.behavior = .transient
    popover.animates = true
    popover.delegate = self
    popover.contentViewController = NSHostingController(
      rootView: PopoverView(model: model, onQuit: { NSApp.terminate(nil) })
    )

    if let btn = item.button {
      let cfg = NSImage.SymbolConfiguration(pointSize: 14, weight: .medium)
      let sym = NSImage(systemSymbolName: "desktopcomputer", accessibilityDescription: "Virtual Macs")?
        .withSymbolConfiguration(cfg)
      sym?.isTemplate = true
      btn.image = sym
      btn.imagePosition = .imageLeading
      btn.action = #selector(togglePopover)
      btn.target = self
      btn.wantsLayer = true

      // Clean macOS-native emerald corner indicator overlaid on the template icon (auto-safe in light & dark menu bars).
      activeDot.backgroundColor = NSColor.systemGreen.cgColor
      activeDot.cornerRadius = 3
      activeDot.frame = CGRect(x: 22, y: 13, width: 6, height: 6)
      activeDot.isHidden = true
      btn.layer?.addSublayer(activeDot)
    }

    model.onBadgeChange = { [weak self] count in self?.updateButton(activeCount: count) }
    model.onOpenWatch = { [weak self] target in self?.openWatch(target) }
    model.onCloseWatch = { [weak self] target in self?.closeWatch(target) }
    model.onClosePopover = { [weak self] in self?.popover.performClose(nil) }
    model.onAlert = { [weak self] title, detail in
      guard let self, !self.popover.isShown else { return }
      let alert = NSAlert()
      alert.messageText = title
      alert.informativeText = detail
      NSApp.activate(ignoringOtherApps: true)
      alert.runModal()
    }

    updateButton(activeCount: 0)
    model.start()
  }

  func applicationWillTerminate(_ note: Notification) {
    for wc in watchWindows.values { wc.stopStreaming() }
  }

  private func updateButton(activeCount: Int) {
    guard let btn = item.button else { return }
    activeDot.isHidden = activeCount == 0
    // Keep the menu bar ultra-clean: icon + green corner dot for 1 active VM; add a crisp "2" only when both VMs are active.
    if activeCount >= 2 {
      btn.attributedTitle = NSAttributedString(
        string: " \(activeCount)",
        attributes: [.font: NSFont.monospacedDigitSystemFont(ofSize: 11.5, weight: .medium)]
      )
    } else {
      btn.attributedTitle = NSAttributedString(string: "")
      btn.title = ""
    }
    btn.layoutSubtreeIfNeeded()
    let y: CGFloat = btn.isFlipped ? 3.5 : max(3.5, btn.bounds.height - 9)
    activeDot.frame = CGRect(x: 22, y: y, width: 5.5, height: 5.5)
    activeDot.cornerRadius = 2.75
  }

  @objc func togglePopover() {
    guard let btn = item.button else { return }
    if popover.isShown {
      popover.performClose(nil)
    } else {
      model.setPopoverOpen(true)
      popover.show(relativeTo: btn.bounds, of: btn, preferredEdge: .minY)
      NSApp.activate(ignoringOtherApps: true)
    }
  }

  func popoverDidClose(_ notification: Notification) {
    model.setPopoverOpen(false)
  }

  private func openWatch(_ target: String) {
    if let existing = watchWindows[target] {
      existing.showWindow(nil)
      existing.window?.makeKeyAndOrderFront(nil)
      NSApp.activate(ignoringOtherApps: true)
      return
    }
    let wc = WatchWindowController(target: target, model: model)
    wc.onClose = { [weak self] t in self?.watchWindows.removeValue(forKey: t) }
    watchWindows[target] = wc
    wc.showWindow(nil)
    wc.window?.makeKeyAndOrderFront(nil)
    NSApp.activate(ignoringOtherApps: true)
  }

  private func closeWatch(_ target: String) {
    guard let wc = watchWindows.removeValue(forKey: target) else { return }
    wc.stopStreaming()
    wc.close()
  }
}

MainActor.assumeIsolated {
  let app = NSApplication.shared
  let delegate = MenuBarApp()
  app.delegate = delegate
  app.setActivationPolicy(.accessory)
  app.run()
}
