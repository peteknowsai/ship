// ship-vms: Pete's graphical menu bar watcher for the Mac VMs (mac-vm.sh).
// Shows an emerald activity badge whenever an agent is working on pete-mac (agent-chrome tabs or
// my-mac commands) or a ship holds ship-mac-1. Clicking opens a graphical popover with live screen
// thumbnails, a safe read-only floating Watch window (~3 fps over SSH, Pin on top), and one-click
// Take Over into Lume's native 60 fps interactive window.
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
  if mineUsedRecently { return "my-mac active" }
  return "Idle · no active agent tabs"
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

  func label(for target: String) -> (name: String, subtitle: String, activeText: String, running: Bool) {
    if target == "mine" {
      return ("Your Mac", "pete-mac", activitySummary(agentTabs: agentTabs, mineUsedRecently: mineUsedRecently), mineRunning)
    }
    if let slot = slots.first(where: { $0.n == target }), slot.held {
      let sub = slot.repo + (slot.lastUsed.map { " · \($0)" } ?? "")
      return ("Ship Slot \(slot.n)", "ship-mac-\(slot.n)", sub, true)
    }
    return ("Ship Slot \(target)", "ship-mac-\(target)", "Free", false)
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

// MARK: - Popover UI (A2 / D1)

struct PopoverView: View {
  @ObservedObject var model: VMModel
  let onQuit: () -> Void

  var body: some View {
    VStack(alignment: .leading, spacing: 10) {
      HStack {
        Text("Mac VMs")
          .font(.system(size: 12, weight: .semibold))
          .foregroundStyle(.secondary)
        Spacer()
        Text("2 max on this Mac")
          .font(.system(size: 11))
          .foregroundStyle(.tertiary)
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
        .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 7))
      }

      // Your Mac (pete-mac) card
      VStack(alignment: .leading, spacing: 8) {
        HStack(spacing: 6) {
          Text("Your Mac")
            .font(.system(size: 13, weight: .semibold))
          Text("· pete-mac")
            .font(.system(size: 11))
            .foregroundStyle(.secondary)
          Spacer()
          mineStatusPill
        }

        if let busy = model.mineBusy {
          HStack(spacing: 8) {
            ProgressView().controlSize(.small)
            Text(busy).font(.system(size: 12)).foregroundStyle(.secondary)
          }
          .padding(.vertical, 6)
        } else if model.mineRunning {
          ThumbnailPreview(image: model.thumbnails["mine"], onTap: { model.watch("mine") })

          Text(activitySummary(agentTabs: model.agentTabs, mineUsedRecently: model.mineUsedRecently))
            .font(.system(size: 11))
            .foregroundStyle(model.mineActive ? .primary : .secondary)
            .lineLimit(1)
            .truncationMode(.tail)

          HStack(spacing: 6) {
            Button { model.watch("mine") } label: {
              Label("Watch", systemImage: "eye")
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.small)

            Button { model.takeOver("mine") } label: {
              Label("Take Over", systemImage: "cursorarrow.click.2")
                .frame(maxWidth: .infinity)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)

            Button { model.stopMine() } label: {
              Image(systemName: "power")
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .help("Shut down Your Mac cleanly (recommended before restarting this Mac)")
          }
        } else {
          Button { model.startMine() } label: {
            Text(model.mine == "" ? "Start Your Mac (first start creates it)" : "Start Your Mac")
              .frame(maxWidth: .infinity)
          }
          .buttonStyle(.borderedProminent)
          .controlSize(.small)
        }
      }
      .padding(10)
      .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 9))
      .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))

      // Ship slots (D1: collapse to 1 line when free, expand to full card when held)
      ForEach(model.slots) { slot in
        if slot.held {
          VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
              Text("Ship Slot \(slot.n)")
                .font(.system(size: 13, weight: .semibold))
              Text("· ship-mac-\(slot.n)")
                .font(.system(size: 11))
                .foregroundStyle(.secondary)
              Spacer()
              StatusBadge(label: "Ship QA", color: .green)
            }

            ThumbnailPreview(image: model.thumbnails[slot.n], onTap: { model.watch(slot.n) })

            Text(slot.repo + (slot.lastUsed.map { " · \($0)" } ?? ""))
              .font(.system(size: 11))
              .foregroundStyle(.secondary)
              .lineLimit(1)
              .truncationMode(.middle)

            HStack(spacing: 6) {
              Button { model.watch(slot.n) } label: {
                Label("Watch", systemImage: "eye").frame(maxWidth: .infinity)
              }
              .buttonStyle(.borderedProminent)
              .controlSize(.small)

              Button { model.takeOver(slot.n) } label: {
                Label("Take Over", systemImage: "cursorarrow.click.2").frame(maxWidth: .infinity)
              }
              .buttonStyle(.bordered)
              .controlSize(.small)
            }
          }
          .padding(10)
          .background(Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 9))
          .overlay(RoundedRectangle(cornerRadius: 9).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
        } else {
          HStack {
            Text("Ship Slot \(slot.n)")
              .font(.system(size: 12, weight: .medium))
            Text("· ship-mac-\(slot.n)")
              .font(.system(size: 11))
              .foregroundStyle(.secondary)
            Spacer()
            Text("Free")
              .font(.system(size: 11, weight: .medium))
              .foregroundStyle(.secondary)
              .padding(.horizontal, 7)
              .padding(.vertical, 2)
              .background(Color.primary.opacity(0.06), in: RoundedRectangle(cornerRadius: 5))
          }
          .padding(.horizontal, 10)
          .padding(.vertical, 8)
          .overlay(
            RoundedRectangle(cornerRadius: 8)
              .strokeBorder(Color.primary.opacity(0.1), style: StrokeStyle(lineWidth: 1, dash: [4, 3]))
          )
        }
      }

      if model.slots.isEmpty && model.mine == nil {
        Text("mac-vm.sh status returned nothing")
          .font(.system(size: 11))
          .foregroundStyle(.secondary)
      }

      Divider()

      HStack {
        Button {
          model.refresh()
          model.captureVisibleThumbnails()
        } label: {
          Label("Refresh", systemImage: "arrow.clockwise")
            .font(.system(size: 11))
        }
        .buttonStyle(.plain)
        .foregroundStyle(.secondary)

        Spacer()

        Button("Quit", action: onQuit)
          .buttonStyle(.plain)
          .font(.system(size: 11, weight: .medium))
          .foregroundStyle(.secondary)
          .keyboardShortcut("q", modifiers: .command)
      }
      .padding(.horizontal, 2)
    }
    .padding(12)
    .frame(width: 340)
  }

  @ViewBuilder
  private var mineStatusPill: some View {
    if let busy = model.mineBusy {
      StatusBadge(label: busy, color: .orange)
    } else if model.mineActive {
      StatusBadge(label: "Agent working", color: .green)
    } else if model.mineRunning {
      StatusBadge(label: "Running", color: .secondary)
    } else {
      StatusBadge(label: "Stopped", color: .secondary)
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
    .padding(.vertical, 2)
    .background((color == .secondary ? Color.primary.opacity(0.06) : color.opacity(0.14)),
                in: RoundedRectangle(cornerRadius: 5))
  }
}

struct ThumbnailPreview: View {
  let image: NSImage?
  let onTap: () -> Void
  @State private var hovered = false

  var body: some View {
    ZStack {
      RoundedRectangle(cornerRadius: 6)
        .fill(Color.black.opacity(0.85))
      if let image {
        Image(nsImage: image)
          .resizable()
          .aspectRatio(contentMode: .fit)
          .clipShape(RoundedRectangle(cornerRadius: 6))
      } else {
        HStack(spacing: 6) {
          ProgressView().controlSize(.small)
          Text("Capturing screen…")
            .font(.system(size: 11))
            .foregroundStyle(.secondary)
        }
      }
      if hovered {
        RoundedRectangle(cornerRadius: 6)
          .fill(Color.black.opacity(0.35))
        Label("Open Watch", systemImage: "eye")
          .font(.system(size: 12, weight: .semibold))
          .foregroundStyle(.white)
          .padding(.horizontal, 10)
          .padding(.vertical, 5)
          .background(Color.black.opacity(0.65), in: RoundedRectangle(cornerRadius: 6))
      }
    }
    .frame(height: 170)
    .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.primary.opacity(0.12), lineWidth: 1))
    .contentShape(Rectangle())
    .onHover { hovered = $0 }
    .onTapGesture(perform: onTap)
  }
}

// MARK: - Read-Only Watch Window (A3 -> A4 / B1)

@MainActor
final class WatchState: ObservableObject {
  @Published var image: NSImage?
  @Published var pinned = false
  @Published var showReadOnlyHint = false
  @Published var fpsText = "connecting…"
  private var hintTask: Task<Void, Never>?

  func flashHint() {
    showReadOnlyHint = true
    hintTask?.cancel()
    hintTask = Task {
      try? await Task.sleep(nanoseconds: 2_500_000_000)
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
        StatusBadge(label: "Watching · read-only", color: .green)
        Text(info.activeText)
          .font(.system(size: 11))
          .foregroundStyle(.secondary)
          .lineLimit(1)
          .truncationMode(.tail)
        Spacer()
        Text(state.fpsText)
          .font(.system(size: 10.5, design: .monospaced))
          .foregroundStyle(.tertiary)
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
            Image(systemName: "macwindow")
              .font(.system(size: 28))
              .foregroundStyle(.secondary)
            Text("\(info.name) is not running")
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
          Text("Read-only view — click Take Over to control this VM")
            .font(.system(size: 12, weight: .medium))
            .foregroundStyle(.white)
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Color.black.opacity(0.8), in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.white.opacity(0.18), lineWidth: 1))
            .padding(.bottom, 16)
            .transition(.opacity)
        }
      }
      .contentShape(Rectangle())
      .onTapGesture { state.flashHint() }
    }
    .frame(minWidth: 520, minHeight: 400)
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
      contentRect: NSRect(x: 0, y: 0, width: 860, height: 670),
      styleMask: [.titled, .closable, .miniaturizable, .resizable],
      backing: .buffered,
      defer: false
    )
    let info = model.label(for: target)
    win.title = "\(info.name) (\(info.subtitle)) — Watch"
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
        let t0 = Date()
        let img = fetchFrame(tgt, timeout: 4)
        let ms = Int(Date().timeIntervalSince(t0) * 1000)
        await MainActor.run { [weak self] in
          guard let self else { return }
          if let img {
            self.state.image = img
            self.model.thumbnails[tgt] = img
            self.state.fpsText = "\(ms) ms"
          } else {
            self.state.fpsText = "retrying…"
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

  func applicationDidFinishLaunching(_ note: Notification) {
    popover.behavior = .transient
    popover.animates = true
    popover.delegate = self
    popover.contentViewController = NSHostingController(
      rootView: PopoverView(model: model, onQuit: { NSApp.terminate(nil) })
    )

    if let btn = item.button {
      btn.action = #selector(togglePopover)
      btn.target = self
      btn.imagePosition = .imageLeading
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
    btn.image = NSImage(systemSymbolName: "macwindow", accessibilityDescription: "Mac VMs")
    if activeCount > 0 {
      let s = NSMutableAttributedString(string: " ")
      if let dotImg = NSImage(systemSymbolName: "circle.fill", accessibilityDescription: "Active")?
          .withSymbolConfiguration(.init(pointSize: 7, weight: .bold)) {
        let tinted = NSImage(size: dotImg.size, flipped: false) { rect in
          dotImg.draw(in: rect)
          NSColor.systemGreen.set()
          rect.fill(using: .sourceAtop)
          return true
        }
        tinted.isTemplate = false
        let att = NSTextAttachment()
        att.image = tinted
        att.bounds = CGRect(x: 0, y: 1.5, width: 7, height: 7)
        s.append(NSAttributedString(attachment: att))
      }
      s.append(NSAttributedString(
        string: " \(activeCount)",
        attributes: [.font: NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .medium)]
      ))
      btn.attributedTitle = s
    } else {
      btn.attributedTitle = NSAttributedString(string: "")
      btn.title = ""
    }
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
