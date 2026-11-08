// The data the page is drawn from, as Rust writes it: `src/html/viewmodel.rs`
// is where it is worked out and where its form is documented, and these types
// are that form. Nothing here exists at run time -- it is what the page is
// checked against, so that a field renamed in Rust is a mistake here too.
//
// The keys of a row are short because a big diff has many of them (`k` kind,
// `o`/`n` the line numbers, `t` the text, `w` the words that changed).

/** A piece of a line: its text, or its text with the kind that colors it. */
export type Token = string | [kind: string, text: string];

/** `c` unchanged, `a` added, `d` removed. */
export type RowKind = 'c' | 'a' | 'd';

export interface Row {
  k: RowKind;
  /**
   * The line number on the old and the new side; absent where the line is not
   * on that side.
   */
  o?: number;
  n?: number;
  t: Token[];
  /** `[start, end)` in UTF-16 units of the text. */
  w?: [number, number][];
}

export interface Hunk {
  header: string;
  rows: Row[];
}

/** A run of lines the diff doesn't show (the same on both sides). */
export interface Gap {
  /** How many lines, and the old and new number of the first of them. */
  n: number;
  o: number;
  w: number;
  /** The lines themselves, where the page has them (an export carries some). */
  t?: Token[][];
  /** The same as plain text, where an export carries them that way instead. */
  s?: string[];
  /** Whether they can be had at all: the text of the file is known. */
  x?: boolean;
}

export type FileStatus = 'modified' | 'added' | 'deleted' | 'renamed' | 'binary' | 'context';

export interface FileData {
  path: string;
  old_path?: string;
  status: FileStatus;
  /** What was done to a binary file, which has no lines to tell it by. */
  change?: 'added' | 'deleted' | 'renamed' | 'modified';
  /** A binary file that is a picture: its versions' digests, each where
   * the review holds it. */
  image?: { old?: string; new?: string };
  /**
   * The two versions' digests: a file marked as looked at is taken for a new
   * one when this changes.
   */
  sig?: string;
  /** A review of several repositories: the directory of the one it is in. */
  repo?: string;
  hunks: Hunk[];
  /**
   * One before the first hunk, one between each two, one after the last;
   * `null` where nothing is left out.
   */
  gaps?: (Gap | null)[];
}

export type Side = 'new' | 'old';

/** Why the lines a thread is about are not in a revision. */
export type Absence = 'deleted' | 'not-yet' | 'unknown';

/** Where a thread is in one revision. */
export type Placement =
  | {
      kind: 'line';
      file: string;
      side: Side;
      start: number;
      end: number;
      /** The old-side lines a `new` placement also covers (a replaced block). */
      old_range?: [number, number];
      /** Which of the palette's colors is the thread's. */
      color: number;
    }
  | { kind: 'file'; file: string }
  | { kind: 'global' }
  | { kind: 'point'; file: string; before: number; absence: Absence; was: string[] }
  /** The versions needed to place it are not held. */
  | { kind: 'unplaced'; file: string; was: string[] };

/** One repository of a revision of a review of several. */
export interface RevisionRepo {
  /** Its directory under the project's. */
  path: string;
  /** The commits compared from and up to, short. */
  base: string;
  head: string;
  /** What it was compared up to, as asked (a branch, a commit; `HEAD`). */
  target: string;
  /** Its color (`lib.repoColor`): the same in every revision. */
  color: number;
}

export interface RevisionData {
  /** The revision's id: what a mark of a file looked at is kept by. */
  id: string;
  label: string;
  /** When it was recorded (RFC 3339): the page says it in the reader's time. */
  at: string;
  /** The diff's files, then the ones only threads bring in. */
  files: FileData[];
  placements: Record<string, Placement>;
  /** The thread ids in the order of the thread list. */
  order: string[];
  /** The diff's files the review leaves out (`Settings.ignore`). */
  ignored?: string[];
  /** A review of several repositories: the ones this revision has. */
  repos?: RevisionRepo[];
  /** The signed-in name's marks of files looked at here (served page only),
   * by path: what each was when marked, or `null` where the mark was taken
   * back (see `state/viewed.ts`). */
  viewed?: Record<string, string | null>;
}

// ---- a comment's text -----------------------------------------------------

/**
 * A comment's text as it was parsed (see `src/html/markdown.rs`): a string is
 * text, and everything else is an element with children in `c`. There is no
 * HTML anywhere in it.
 */
export type DocNode = string | DocElement;

export interface DocElement {
  t: string;
  /** The children of an element that has any. */
  c?: DocNode[];
  /** The text of `code` and `pre`. */
  s?: string;
  /** `h`: which level. `ol`: which number it starts at. */
  l?: number;
  start?: number;
  /** `pre`: the language it was marked with. */
  lang?: string;
  /** `a`: where it points, if it is one of the addresses we follow. */
  href?: string;
  /** A link's target that is no address: a place of the review it may name
   * (`src/a.ts:3@1`), never gone to as an address. */
  ref?: string;
  /** `table`: how each column is set. */
  al?: (string | null)[];
  /** `image` and `file`: which attachment it shows, and an image's description. */
  id?: string;
  alt?: string;
}

// ---- the review -----------------------------------------------------------

export interface Reaction {
  emoji: string;
  authors: string[];
}

export interface CommentData {
  id: string;
  author: string;
  /** RFC 3339, UTC. */
  at: string;
  doc: DocNode[];
  /** The text as written; the served page has it, to edit it. */
  body?: string;
  /**
   * Taken out: a thread's first comment is kept, with no text, while replies
   * stand on it.
   */
  deleted?: boolean;
  reactions?: Reaction[];
}

export interface ThreadData {
  id: string;
  resolved: boolean;
  /** The first comment, then the replies. */
  comments: CommentData[];
}

/** The review's own settings, as they are saved in it. */
export interface Settings {
  attachment_limit: number;
  title?: string;
  ignore_whitespace?: boolean;
  /** Files left out of what is shown, written as a `.gitignore` is. */
  ignore?: string;
}

/** This machine's settings (`diffnote config`), which apply to every review. */
export interface UserSettings {
  author?: string;
  /** How the page is shown, kept for every review (served page only). */
  view?: ViewPrefs;
  /** Lists of files to leave out, by name, for any review to take. */
  ignore_presets?: IgnorePreset[];
}

/** A named list of files to leave out, written as a `.gitignore` is. */
export interface IgnorePreset {
  name: string;
  patterns: string;
}

/** How the page is shown, as the reader last chose it. */
export interface ViewPrefs {
  layout?: 'unified' | 'split' | 'new';
  hide_resolved?: boolean;
  wrap?: boolean;
  sync_scroll?: boolean;
  sidebar_width?: number;
}

/** A number of things, and how many bytes they are. */
export interface Count {
  count: number;
  bytes: number;
}

/** One image or other file attached to a comment. */
export interface AttachedData {
  /** The digest it is stored and referred to by. */
  id: string;
  kind: 'image' | 'file';
  /** An image's media type; other files' types are never read. */
  media_type?: string;
  size: number;
  /** What the file was called where it was attached from; absent if it came
   * without a name, as a pasted screenshot does. */
  name?: string;
}

/** What the bundle holds, for the screens that show it. */
export interface BundleInfo {
  size: number;
  revisions: number;
  images: Count;
  files: Count;
  /** Biggest first. Which comments use one is worked out by the page. */
  attachments: AttachedData[];
}

/** One commit of a revision's trail, as the timeline lists it. */
export interface TimelineCommit {
  id: string;
  short: string;
  author: string;
  /** RFC 3339, in the offset it was written in. */
  at: string;
  subject: string;
  body?: string;
  files?: { path: string; old_path?: string; status: string }[];
  /** The repository it is in, for a review of several. */
  repo?: string;
}

/**
 * What happened to the review, oldest first: the event log as a reader reads
 * it. A comment says which one it is, not what it says -- its text is in
 * `threads`, where the rest of the page reads it from.
 */
export type TimelineEntry =
  | { kind: 'started'; at: string }
  | { kind: 'revision'; at: string; rev: number; label: string; commits?: TimelineCommit[] }
  | { kind: 'comment'; at: string; author: string; thread: string; reply?: boolean; comment: string }
  | { kind: 'resolved'; at: string; author: string; thread: string }
  | { kind: 'reopened'; at: string; author: string; thread: string };

/** What every revision is compared with. */
export type BaseData =
  | { kind: 'git'; id: string }
  | { kind: 'files'; at: string }
  /** A review of several repositories: each one's base commit. */
  | { kind: 'workspace'; repos: { path: string; id: string }[] };

// ---- the first screen ------------------------------------------------------

/** A commit, as the first screen names it. */
export interface SetupCommit {
  id: string;
  short: string;
  subject: string;
}

/** One commit a repository can be reviewed from, and what that would review. */
export interface SetupCandidate extends SetupCommit {
  /** What to ask for it by. */
  rev: string;
  /** The names it goes by: where the work left the default branch, that
   * branch's tip, or `HEAD` itself. */
  names: { kind: 'fork' | 'branch' | 'head'; branch?: string }[];
  /** How many files its tree holds. */
  files: number;
}

export interface SetupRepo {
  /** Relative to the directory; empty for the one repository. */
  path: string;
  branch: string | null;
  head: SetupCommit;
  default_branch: string | null;
  candidates: SetupCandidate[];
  /** The base a review of it starts from, which leaves it something to
   * review: where the work left the default branch, else the commit before
   * `HEAD` (the default branch is what is checked out), else `HEAD`. */
  suggested: SetupCommit & { why: 'fork' | 'previous' | 'head' };
}

export interface SetupKind {
  ok: boolean;
  why?: string;
}

export type ReviewKind = 'git' | 'workspace' | 'raw';

/** What the first screen starts from (see `src/setup.rs`). */
export interface SetupData {
  review: string;
  /** The kind the directory looks like. */
  kind: ReviewKind;
  kinds: Record<ReviewKind, SetupKind>;
  git: SetupRepo | null;
  repos: SetupRepo[];
  depth: number;
  title?: string;
  snapshot?: 'changed' | 'full';
}

/** A commit typed in as a base, and how many files its tree holds. */
export interface SetupPreview extends SetupCommit {
  files: number;
}

/** What comparing from a base up to a target takes in: the target, how
 * many commits and files, which commits (newest first), and the base's id. */
export interface SetupSpan extends SetupCommit {
  commits: number;
  files: number;
  ids: string[];
  from: string;
}

/** A name a commit of the graph goes by. */
export interface GraphRef {
  name: string;
  kind: 'head' | 'branch' | 'remote' | 'tag';
}

/** One commit of a repository's graph, and where it is drawn (see
 * `GraphRow` in `src/setup.rs`): its column, the columns that come down
 * into it, go on down from it, and pass by it. */
export interface GraphRow extends SetupCommit {
  author: string;
  at: string;
  refs?: GraphRef[];
  lane: number;
  up: number[];
  down: number[];
  through: number[];
}

/** A repository's history to choose a range from: newest first. */
export interface SetupGraph {
  rows: GraphRow[];
  lanes: number;
  more: boolean;
}

export interface SetupRaw {
  files: number;
  bytes: number;
}

/** What the first screen asks for (see `Choice` in `src/setup.rs`). */
export interface SetupChoice {
  kind: ReviewKind;
  title?: string;
  snapshot?: 'changed' | 'full';
  base?: string;
  repos?: { path: string; base: string; target?: string }[];
}

export interface ViewModel {
  version: number;
  /**
   * A digest of the review's log when this was made: what the page compares to
   * see whether the review has changed under it.
   */
  stamp: string;
  /** Whether the page can change the review (the served one). */
  interactive: boolean;
  title: string | null;
  base: BaseData | null;
  threads: ThreadData[];
  /** Oldest first; the last is shown first. */
  revisions: RevisionData[];
  /** What happened to the review, oldest first. */
  timeline?: TimelineEntry[];
  /** The most an attached file may weigh, in bytes. */
  attachment_limit: number;
  /** Whether lines that differ only in white space start out as unchanged. */
  ignore_whitespace?: boolean;
  /**
   * The pictures and other files the comments show, by id, as `data:`
   * addresses. An exported page carries them; the served one asks for them.
   */
  images?: Record<string, string>;
  attachments?: Record<string, string>;
  /** The pictures the diff's files are, by digest (an exported page carries
   * them; the served one asks the server). */
  blobs?: Record<string, string>;

  // Only the served page has these.

  /** How long the review's log was (the served page keeps count). */
  events?: number;
  /** The comments the page may edit or delete, and which of them it has. */
  editable?: string[];
  changed?: string[];
  /** The name comments are written under. */
  author?: string;
  settings?: Settings;
  bundle?: BundleInfo;
  user_settings?: UserSettings;
  /**
   * Whether the page may ask for what was added to the target since it
   * started.
   */
  refreshable?: boolean;
  /** Whether the page is the first screen, while there is no review yet
   * (served page only; what it is drawn from is asked for apart). */
  making?: boolean;
  /** This program's version, to tell a newer release by (served page only). */
  app_version?: string;
  /** A review of several repositories: which, as it is now (served page only). */
  workspace?: { repos: WorkspaceRepo[] };
}

/** One repository of a review of several, as the settings screen lists it. */
export interface WorkspaceRepo {
  path: string;
  /** The base's id, short. */
  base: string;
  /** What each `review` compares up to (`HEAD`, or what was named). */
  target: string;
  /** Whether it is where the review says, from where the page is served. */
  present: boolean;
}

// ---- what the server answers ----------------------------------------------

/**
 * Every answer says whether it worked; a refusal, and a server that can't be
 * reached, say why in `error`.
 */
export interface Refusal {
  ok: false;
  error: string;
}

export type Answer<T> = Refusal | ({ ok: true } & T);

/**
 * The whole model again, after a change: `events` is how long the log is now,
 * and `added` how much this change put in it.
 */
export type ModelAnswer = Answer<{ model: ViewModel; events?: number; added?: number }>;

/**
 * A file opened to look at: its first lines as a hunk of unchanged lines, how
 * many it has, and where the next ones start (`null` at the end).
 */
export interface OpenedFile {
  path: string;
  total: number;
  hunks: Hunk[];
  next: number | null;
}

export type TreeEntry =
  | { kind: 'dir'; path: string; name: string; count: number }
  | { kind: 'file'; path: string; name: string };

export type TreeAnswer = Answer<{
  entries: TreeEntry[];
  /** Said instead of the entries (nothing here), or beside them (a warning). */
  message: string | null;
  note: string | null;
  /** How many more there are than are listed. */
  more: number;
}>;

/** What is attached to a comment, after uploading it. */
export type UploadAnswer = Answer<{ id: string; size: number; bundle_size: number }>;
