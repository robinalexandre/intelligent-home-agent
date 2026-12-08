import SwiftUI

/// A list and what it opened (DESIGN §19.3), over one ordered path held by the caller (the
/// router): side by side when the system gives two panes (the unfolded Duo held in landscape),
/// one stack otherwise. The only place, with the `ScopePicker` rule, that checks iOS 27.1.
///
/// The path is everything opened from the root, in order. Its leading lists (`isList`) slide
/// into the list pane, so the list pane always shows the deepest list with Back to the one
/// before; the first value after them is the item of the detail pane and the rest is pushed on
/// the detail pane's stack. With one pane, the whole path is one stack. Folding only regroups
/// the same path, so nothing opened is lost (§19.5).
///
/// Every list drawn here (the root and each list of the path) gets a `paneContext`, so a
/// `PaneLink` in it opens its value one level below that list: in the detail pane when that list
/// is the list pane, pushed otherwise. A feature never nests its own `AdaptivePanes`.
public struct AdaptivePanes<Value: Hashable & Sendable, Root: View, Destination: View>: View {
    private enum Model {
        case path(Binding<[Value]>, isList: (Value) -> Bool, companion: Companion?)
        case selection(Binding<Value?>, path: Binding<NavigationPath>?)
    }

    /// What the detail pane shows while the list pane's deepest list (`nil`: the root) has
    /// nothing open beside it; `nil` there leaves "Rien de sélectionné". A list whose own
    /// screen describes something (Savoir's groups or fiche) fills the pane this way.
    public typealias Companion = (Value?) -> AnyView?

    private let model: Model
    let root: Root
    let destination: (Value) -> Destination

    public init(
        path: Binding<[Value]>,
        isList: @escaping (Value) -> Bool,
        companion: Companion? = nil,
        @ViewBuilder root: () -> Root,
        @ViewBuilder destination: @escaping (Value) -> Destination
    ) {
        model = .path(path, isList: isList, companion: companion)
        self.root = root()
        self.destination = destination
    }

    /// A list and one selected detail, for a screen outside the app shell (the component
    /// gallery). Inside the app a feature never uses it: the shell's panes hold the path, and a
    /// list only places `PaneLink`s (ARCHITECTURE §4.1).
    public init(
        selection: Binding<Value?>,
        path: Binding<NavigationPath>? = nil,
        @ViewBuilder list: () -> Root,
        @ViewBuilder detail: @escaping (Value) -> Destination
    ) {
        model = .selection(selection, path: path)
        root = list()
        destination = detail
    }

    public var body: some View {
        switch model {
        case .path(let path, let isList, let companion):
            #if os(iOS)
            if #available(iOS 27.1, *) {
                ArrangedPanes(path: path, isList: isList, companion: companion, root: root, destination: destination)
            } else {
                SinglePane(path: path, root: root, destination: destination)
            }
            #else
            SinglePane(path: path, root: root, destination: destination)
            #endif
        case .selection(let selection, let path):
            SelectionPanes(selection: selection, externalPath: path, list: root, detail: destination)
        }
    }
}

/// How many values of `path` sit in the list pane: its leading lists.
func listPaneCount<Value>(_ path: [Value], isList: (Value) -> Bool) -> Int {
    path.prefix(while: isList).count
}

/// What a row inside `AdaptivePanes` needs to know: whether the detail sits beside its list,
/// which value its list has open, and how to open one.
public struct PaneContext {
    /// The list is the list pane and its detail sits beside it.
    public var isSplit: Bool
    public var selected: AnyHashable?
    /// This view is the detail pane of a split (or pushed on it).
    public var isDetailPane: Bool
    var open: (@MainActor (AnyHashable) -> Void)?
    /// Whether a value opens in the detail beside the list; one that does not (a list) slides
    /// in the same pane. `nil`: every value opens beside it.
    var opensInDetail: (@MainActor (AnyHashable) -> Bool)?
    /// Mac: the list column's selection, which `PaneList` hands to `List(selection:)` so the
    /// rows get the system's highlight, focus and arrow keys. Setting it opens the value.
    public var selection: Binding<AnyHashable?>?

    public init(
        isSplit: Bool, selected: AnyHashable?, isDetailPane: Bool = false,
        opensInDetail: (@MainActor (AnyHashable) -> Bool)? = nil,
        selection: Binding<AnyHashable?>? = nil,
        open: (@MainActor (AnyHashable) -> Void)?
    ) {
        self.isSplit = isSplit
        self.selected = selected
        self.isDetailPane = isDetailPane
        self.opensInDetail = opensInDetail
        self.selection = selection
        self.open = open
    }

    @MainActor public func select(_ value: some Hashable) {
        open?(AnyHashable(value))
    }

    /// This view sits inside panes that open values (`select` does something).
    public var opensValues: Bool { open != nil }

    /// `value` opens in the detail beside this list: its row highlights while open and has no
    /// chevron. A value that pushes (one pane, or a list that slides in the list pane) keeps
    /// the chevron.
    @MainActor public func opensBeside(_ value: some Hashable) -> Bool {
        isSplit && (opensInDetail?(AnyHashable(value)) ?? true)
    }

    @MainActor public func isSelected(_ value: some Hashable) -> Bool {
        opensBeside(value) && selected == AnyHashable(value)
    }

    public static var standalone: PaneContext { PaneContext(isSplit: false, selected: nil, open: nil) }

    /// The context of the list at `level` of `path` (-1 for the root): opening a value replaces
    /// whatever that list had opened.
    @MainActor static func level<Value: Hashable & Sendable>(
        _ level: Int, of path: Binding<[Value]>, isSplit: Bool, isDetailPane: Bool, isList: ((Value) -> Bool)? = nil
    ) -> PaneContext {
        let current = path.wrappedValue
        let selected = current.indices.contains(level + 1) ? AnyHashable(current[level + 1]) : nil
        var opensInDetail: (@MainActor (AnyHashable) -> Bool)?
        if let isList {
            opensInDetail = { value in
                guard let value = value.base as? Value else { return true }
                return !isList(value)
            }
        }
        return PaneContext(isSplit: isSplit, selected: selected, isDetailPane: isDetailPane, opensInDetail: opensInDetail) { value in
            guard let value = value.base as? Value else { return }
            path.wrappedValue = Array(path.wrappedValue.prefix(level + 1)) + [value]
        }
    }
}

extension EnvironmentValues {
    @Entry public var paneContext: PaneContext = .standalone
    /// Inside a `PaneList` that selects: a `PaneLink` is a tagged row, not a button.
    @Entry var paneListSelects = false
}

/// The `List` of a list screen (ARCHITECTURE §4.1). On the Mac list column it is
/// `List(selection:)` over the column's selection, so rows get the native highlight, focus,
/// ↑ ↓ and Return, and a selected `PaneLink` opens its item in the detail column. Elsewhere a
/// plain `List`. Style it as a `List` (`.listStyle`, `.searchable`…).
public struct PaneList<Content: View>: View {
    let content: Content
    @Environment(\.paneContext) private var context

    public init(@ViewBuilder content: () -> Content) {
        self.content = content()
    }

    public var body: some View {
        #if os(macOS)
        if let selection = context.selection {
            List(selection: selection) { content }
                .environment(\.paneListSelects, true)
        } else {
            List { content }
        }
        #else
        List { content }
        #endif
    }
}

/// A row that opens `value` beside or below its list: replaces the detail pane when split,
/// pushes otherwise. Highlighted while it is the detail beside its list; a chevron says
/// "push". In a Mac `PaneList`, a row whose value opens in the detail is a tagged row of the
/// list's selection; a list it opens stays a button, so arrow keys never push a list.
public struct PaneLink<Value: Hashable, Label: View>: View {
    let value: Value
    let showsChevron: Bool
    let label: Label
    @Environment(\.paneContext) private var context
    @Environment(\.paneListSelects) private var listSelects

    /// `showsChevron: false` for a row that draws its own trailing controls (and chevron).
    public init(value: Value, showsChevron: Bool = true, @ViewBuilder label: () -> Label) {
        self.value = value
        self.showsChevron = showsChevron
        self.label = label()
    }

    public var body: some View {
        if listSelects, context.opensBeside(value) {
            label
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(.rect)
                .tag(AnyHashable(value))
        } else {
            button
        }
    }

    private var button: some View {
        let isSelected = context.isSelected(value)
        return Button {
            context.select(value)
        } label: {
            HStack(spacing: Spacing.s) {
                label
                if showsChevron, !context.opensBeside(value) {
                    PaneChevron()
                }
            }
            .contentShape(.rect)
        }
        .tint(.primary)
        .listRowBackground(isSelected ? Color.hub.tint.opacity(0.14) : nil)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

/// The disclosure chevron of a `PaneLink` that pushes.
public struct PaneChevron: View {
    public init() {}

    public var body: some View {
        Image(systemName: "chevron.forward")
            .font(.footnote.weight(.semibold))
            .foregroundStyle(.tertiary)
            .accessibilityHidden(true)
    }
}

struct SinglePane<Value: Hashable & Sendable, Root: View, Destination: View>: View {
    @Binding var path: [Value]
    let root: Root
    let destination: (Value) -> Destination

    var body: some View {
        NavigationStack(path: $path) {
            root
                .environment(\.paneContext, .level(-1, of: $path, isSplit: false, isDetailPane: false))
                .navigationDestination(for: Value.self) { value in
                    destination(value)
                        .environment(\.paneContext, .level(level(of: value), of: $path, isSplit: false, isDetailPane: false))
                }
        }
    }

    private func level(of value: Value) -> Int {
        path.lastIndex(of: value) ?? path.count - 1
    }
}

#if os(iOS)
@available(iOS 27.1, *)
struct ArrangedPanes<Value: Hashable & Sendable, Root: View, Destination: View>: View {
    @Binding var path: [Value]
    let isList: (Value) -> Bool
    var companion: ((Value?) -> AnyView?)?
    let root: Root
    let destination: (Value) -> Destination
    @State private var width = PaneSplit()

    /// Two panes only when the screen is wide enough and there is something to show beside the
    /// list: a screen that splits by itself (Aujourd'hui, Réglages…) then gets the whole width
    /// instead of being split twice.
    private var isSplit: Bool {
        width.isWide && (path.indices.contains(listCount) || companionView != nil)
    }

    private var companionView: AnyView? {
        companion?(listCount > 0 ? path[listCount - 1] : nil)
    }

    var body: some View {
        // The list stack stays the first child whatever the width; only the paths regroup, so
        // unfolding never rebuilds the list pane (§19.5). The split is decided from the width
        // alone, never from what the panes hold, so it cannot loop (see `PaneSplit`).
        HStack(spacing: 0) {
            NavigationStack(path: listPath) {
                root
                    .environment(\.paneContext, .level(-1, of: $path, isSplit: isSplit && listCount == 0, isDetailPane: false, isList: isList))
                    .navigationDestination(for: Value.self) { value in
                        let level = level(of: value)
                        destination(value)
                            .environment(\.paneContext, .level(level, of: $path, isSplit: isSplit && level == listCount - 1, isDetailPane: false, isList: isList))
                    }
            }
            .frame(width: isSplit ? width.listWidth : nil)
            if isSplit {
                Divider().ignoresSafeArea()
                // The detail stack takes the item's identity: opening another item starts a
                // fresh detail, as a push does when single. An id on the item, never on a size.
                NavigationStack(path: detailPath) {
                    Group {
                        if path.indices.contains(listCount) {
                            destination(path[listCount])
                                .environment(\.paneContext, .level(listCount, of: $path, isSplit: false, isDetailPane: true))
                        } else if let companion = companionView {
                            companion
                                .environment(\.paneContext, .level(listCount - 1, of: $path, isSplit: false, isDetailPane: true))
                        } else {
                            EmptyState.nothingSelected
                        }
                    }
                    .navigationDestination(for: Value.self) { value in
                        destination(value)
                            .environment(\.paneContext, .level(level(of: value), of: $path, isSplit: false, isDetailPane: true))
                    }
                }
                .id(detailIdentity)
                .frame(maxWidth: .infinity)
            }
        }
        .paneSplitWidth($width)
    }

    private var listCount: Int { listPaneCount(path, isList: isList) }

    private var detailIdentity: AnyHashable? {
        path.indices.contains(listCount) ? AnyHashable(path[listCount]) : nil
    }

    private func level(of value: Value) -> Int {
        path.lastIndex(of: value) ?? path.count - 1
    }

    /// Split: the leading lists; going back there drops what the popped list had opened.
    /// Single: the whole path.
    private var listPath: Binding<[Value]> {
        Binding {
            isSplit ? Array(path.prefix(listCount)) : path
        } set: { new in
            guard isSplit else {
                path = new
                return
            }
            if new != Array(path.prefix(listCount)) { path = new }
        }
    }

    /// Split: what is pushed beyond the item of the detail pane. Single: nothing.
    private var detailPath: Binding<[Value]> {
        Binding {
            isSplit ? Array(path.dropFirst(listCount + 1)) : []
        } set: { new in
            guard isSplit, path.count > listCount else { return }
            path = Array(path.prefix(listCount + 1)) + new
        }
    }
}

/// Reads whether the arrangement currently lays its panes side by side.
///
/// The split moves the detail between the panes, which changes what the arrangement measures,
/// which can change its axis again: set from inside the layout pass, that loop never ends and
/// the system kills the app (seen on the unfolded Duo opening a PR or a sheet). So the new value
/// is applied after the pass, and a value that keeps flipping is held until it settles.
@available(iOS 27.1, *)
public struct SplitProbe: View {
    @Binding var isSplit: Bool
    @Environment(\.splitArrangementAxis) private var axis
    @State private var flips = SplitFlips()

    public init(isSplit: Binding<Bool>) {
        _isSplit = isSplit
    }

    public var body: some View {
        Color.clear
            .onChange(of: axis, initial: true) { _, axis in
                let split = axis == .horizontal
                Task { @MainActor in
                    guard split != isSplit, flips.allow(at: .now) else { return }
                    isSplit = split
                }
            }
    }
}
#endif

/// Whether a container is wide enough for two panes, and how wide its list pane is.
///
/// Decided from the container's width only, with a gap between the widths that split and
/// unsplit, so neither what the panes hold nor a width hovering at the edge can make it flip.
/// The unfolded Duo (626 pt upright, 890 pt on its side) splits; its cover display, a plain
/// iPhone upright and any pane already beside another do not.
public struct PaneSplit: Equatable, Sendable {
    public static let splitWidth: CGFloat = 600
    public static let unsplitWidth: CGFloat = 560
    public static let listRatio: CGFloat = 0.44
    public static let listMinimum: CGFloat = 320

    public private(set) var isWide = false
    public private(set) var containerWidth: CGFloat = 0

    public init() {}

    public var listWidth: CGFloat {
        max(Self.listMinimum, (containerWidth * Self.listRatio).rounded())
    }

    /// The state after the container measured `width`.
    public func measured(_ width: CGFloat) -> PaneSplit {
        var next = self
        next.containerWidth = width
        next.isWide = isWide ? width >= Self.unsplitWidth : width >= Self.splitWidth
        return next
    }
}

#if os(iOS)
extension View {
    /// Keeps `split` in step with this view's width, applied after the layout pass.
    func paneSplitWidth(_ split: Binding<PaneSplit>) -> some View {
        onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width in
            let next = split.wrappedValue.measured(width)
            guard next != split.wrappedValue else { return }
            Task { @MainActor in split.wrappedValue = split.wrappedValue.measured(width) }
        }
    }
}
#endif

/// At most `limit` changes of the split within `window`: past that, the arrangement is
/// fighting the content and the current layout is kept.
public final class SplitFlips {
    private var times: [Date] = []
    private let limit: Int
    let window: TimeInterval

    public init(limit: Int = 3, window: TimeInterval = 1.5) {
        self.limit = limit
        self.window = window
    }

    public func allow(at now: Date) -> Bool {
        times.removeAll { now.timeIntervalSince($0) > window }
        guard times.count < limit else { return false }
        times.append(now)
        return true
    }
}

/// The selected value of a single-stack `SelectionPanes`, as the first element of its path.
struct PaneSelection<Value: Hashable & Sendable>: Hashable, Sendable {
    let value: Value
}

/// `AdaptivePanes(selection:)`: one selected value, and what is pushed beyond it, cleared when
/// the selection changes.
///
/// Split, the path is the detail pane's own stack. In one stack, the selection is the path's
/// first element (`PaneSelection`) and what the detail pushes follows it: a destination shown
/// with `navigationDestination(item:)` would always sit above the path, so a `NavigationLink`
/// in the detail would push its screen underneath and show the detail again.
struct SelectionPanes<Selection: Hashable & Sendable, ListContent: View, Detail: View>: View {
    @Binding var selection: Selection?
    let externalPath: Binding<NavigationPath>?
    let list: ListContent
    let detail: (Selection) -> Detail
    @State private var ownPath = NavigationPath()
    #if os(iOS)
    @State private var width = PaneSplit()
    private var isSplit: Bool { width.isWide }
    #endif

    var body: some View {
        Group {
            #if os(iOS)
            if #available(iOS 27.1, *) {
                arranged
            } else {
                single
            }
            #else
            single
            #endif
        }
        .onChange(of: selection, initial: true) { _, selection in
            reset(to: selection)
        }
        .onChange(of: isSplitNow) { _, _ in
            reset(to: selection)
        }
        .onChange(of: path.wrappedValue.count) { _, count in
            // Back to the list in one stack: nothing is selected any more.
            if !isSplitNow, count == 0, selection != nil { selection = nil }
        }
    }

    /// The path for `selection` alone: empty when split, the selection itself in one stack.
    private func reset(to selection: Selection?) {
        var stack = NavigationPath()
        if !isSplitNow, let selection { stack.append(PaneSelection(value: selection)) }
        if stack != path.wrappedValue { path.wrappedValue = stack }
    }

    private var path: Binding<NavigationPath> { externalPath ?? $ownPath }

    private var context: PaneContext {
        PaneContext(isSplit: isSplitNow, selected: selection.map(AnyHashable.init)) { value in
            selection = value.base as? Selection
        }
    }

    private var isSplitNow: Bool {
        #if os(iOS)
        isSplit
        #else
        false
        #endif
    }

    private var single: some View {
        NavigationStack(path: path) {
            list
                .environment(\.paneContext, context)
                .navigationDestination(for: PaneSelection<Selection>.self) { detail($0.value) }
        }
    }

    #if os(iOS)
    @available(iOS 27.1, *)
    private var arranged: some View {
        HStack(spacing: 0) {
            NavigationStack(path: isSplit ? .constant(NavigationPath()) : path) {
                list
                    .environment(\.paneContext, context)
                    .navigationDestination(for: PaneSelection<Selection>.self) { detail($0.value) }
            }
            .frame(width: isSplit ? width.listWidth : nil)
            if isSplit {
                Divider().ignoresSafeArea()
                NavigationStack(path: path) {
                    if let selection {
                        detail(selection)
                    } else {
                        EmptyState.nothingSelected
                    }
                }
                .id(selection)
                .frame(maxWidth: .infinity)
            }
        }
        .paneSplitWidth($width)
    }
    #endif
}

