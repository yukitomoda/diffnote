//! The data the page is drawn from: everything the page needs to know, worked
//! out here (where each thread is in each revision -- the re-anchoring --, the
//! order of the thread list, the lines of each file with their colors, the
//! comments as HTML), and nothing about how it is laid out.
//!
//! The page is a client-side app (see `ui/`): it gets this as JSON, embedded in
//! the HTML. Layouts (unified, side by side) are made from the rows there.
//!
//! Keys of a row are short, since a big diff has many of them: `k` kind
//! (`c` unchanged, `a` added, `d` removed), `o`/`n` the line number on the old
//! and new side (absent where the line isn't there), `t` the text as pieces
//! (`"text"`, or `[kind, "text"]` for a piece of a kind: see `tokens`). The
//! page draws the pieces; there is no HTML in the data.

use super::tokens::{Token, Tokenizer};
use super::*;
use crate::model::Event;
use serde::Serialize;
use std::collections::BTreeMap;

/// The version of this format, for the page to check.
pub const VERSION: u32 = 5;

#[derive(Serialize)]
pub struct ViewModel {
    pub version: u32,
    /// A stamp of the review's log when this was made (its digest): what a page
    /// compares to see whether the review has changed under it.
    pub stamp: String,
    /// The comments the page may edit or delete (served page only): those
    /// added since the server started.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub editable: Vec<String>,
    /// Of those, the ones added or edited in this session (shown tinted).
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub changed: Vec<String>,
    /// The name comments are written under (served page only; the page can
    /// change it for the rest of the session).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub author: Option<String>,
    /// The review's settings as they are, and what the bundle holds (served page
    /// only: for the page that changes them).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub settings: Option<crate::model::Settings>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub bundle: Option<BundleInfo>,
    /// This machine's user-level settings (`diffnote config`; today, just
    /// `author`), for the page that changes them (served page only). Separate
    /// from `settings`: this isn't kept in the bundle, and it applies to every
    /// bundle on this machine, not only this one.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub user_settings: Option<crate::user_config::UserConfig>,
    /// Whether the page may ask the server to take in what was added to the
    /// target since it started (served page only).
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub refreshable: bool,
    /// What every revision is compared with: the review's first snapshot.
    pub base: Option<BaseData>,
    /// Whether the page starts with differences that are only in white space
    /// ignored (the review's default; the page can change it for itself).
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub ignore_whitespace: bool,
    /// The images the comments show, by id, as `data:` addresses (a page that
    /// only shows the review has nowhere else to get them; the served one asks
    /// the server).
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub images: BTreeMap<String, String>,
    /// The same for the other files attached to comments.
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub attachments: BTreeMap<String, String>,
    /// The pictures the diff's files are, by digest, as `data:` addresses
    /// (an exported page; the served one asks the server for them).
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub blobs: BTreeMap<String, String>,
    /// The most a file attached to a comment may weigh, in bytes (the review's
    /// own rule: the page says so before sending what is too big).
    pub attachment_limit: u64,
    /// Whether the page can change the review (the served one).
    pub interactive: bool,
    pub title: Option<String>,
    /// Every thread, whatever the revision (where it is is per revision).
    pub threads: Vec<ThreadData>,
    /// Oldest first; the last is the one shown first.
    pub revisions: Vec<RevisionData>,
    /// What happened to the review, oldest first.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub timeline: Vec<TimelineEntry>,
    /// Whether the page is the first screen, while there is no review yet
    /// (served page only; what it is drawn from is asked for apart, as
    /// working it out may take a while: see `crate::setup`).
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub making: bool,
    /// A review of several repositories: which, as it is now (served page
    /// only; the page adds and takes out).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub workspace: Option<WorkspaceInfo>,
    /// This program's version, for the page to tell whether a newer one has
    /// been released (served page only, and not when asked not to look).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub app_version: Option<String>,
}

#[derive(Serialize)]
pub struct WorkspaceInfo {
    pub repos: Vec<WorkspaceRepo>,
}

#[derive(Serialize)]
pub struct WorkspaceRepo {
    pub path: String,
    /// The base's id, short.
    pub base: String,
    /// What each `review` compares up to (`HEAD`, or what was named).
    pub target: String,
    /// Whether it is where the review says, from where the page is served.
    pub present: bool,
}

#[derive(Serialize)]
pub struct ThreadData {
    pub id: String,
    pub resolved: bool,
    /// The first comment, then the replies.
    pub comments: Vec<CommentData>,
}

#[derive(Serialize)]
pub struct CommentData {
    pub id: String,
    pub author: String,
    /// When it was written (RFC 3339, UTC).
    pub at: String,
    /// The text as a tree (see `markdown`), not HTML.
    pub doc: Vec<serde_json::Value>,
    /// The text as written (served page only: to edit it).
    #[serde(skip_serializing_if = "String::is_empty")]
    pub body: String,
    /// The comment was taken out (a thread's first comment can't be taken out of
    /// the log while replies stand on it: it is kept with no text).
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub deleted: bool,
    /// What people reacted with (see `Reactions`).
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub reactions: Vec<crate::model::Reaction>,
}

/// What a bundle holds, for the page that shows the settings.
#[derive(Serialize)]
pub struct BundleInfo {
    /// The size of the bundle file, in bytes.
    pub size: u64,
    pub revisions: usize,
    pub images: Count,
    pub files: Count,
    /// Every image and other attached file it holds, biggest first. Which
    /// comments use one is worked out by the page, from their text.
    pub attachments: Vec<AttachedData>,
}

/// One image or other file attached to a comment, as the page lists it.
#[derive(Serialize)]
pub struct AttachedData {
    /// The digest it is stored and referred to by.
    pub id: String,
    /// `image` (shown in the comment) or `file` (offered to be saved).
    pub kind: &'static str,
    /// An image's media type (`image/png`); absent for other files, whose
    /// type is never read.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub media_type: Option<&'static str>,
    pub size: u64,
    /// What the file was called where it was attached from; absent if it came
    /// without a name, as a pasted screenshot does.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub name: Option<String>,
}

/// A number of things, and how many bytes they are.
#[derive(Serialize)]
pub struct Count {
    pub count: usize,
    pub bytes: u64,
}

/// What happened to the review, in the order it happened: the event log as a
/// reader reads it. Nothing here is new data -- it is `review.jsonl` and the
/// commit store, put in one order. (Editing and deleting a comment rewrite
/// the log, so this is what the log says now, not an account of every change
/// ever made: see the README.)
#[derive(Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
pub enum TimelineEntry {
    /// The review was made.
    Started { at: String },
    /// A revision was recorded, and the commits it brought with it (those
    /// its trail has and the revision before it had not).
    Revision {
        at: String,
        /// Which tab it is, counting from zero.
        rev: usize,
        label: String,
        #[serde(skip_serializing_if = "Vec::is_empty")]
        commits: Vec<TimelineCommit>,
    },
    /// A comment was written: a thread of its own, or a reply to one.
    Comment {
        at: String,
        author: String,
        /// The thread it belongs to, for going to it.
        thread: String,
        #[serde(skip_serializing_if = "std::ops::Not::not")]
        reply: bool,
        /// Which comment it is: the page reads its text from the thread,
        /// so the model carries it once.
        comment: String,
    },
    /// A thread was resolved, or opened again.
    Resolved {
        at: String,
        author: String,
        thread: String,
    },
    Reopened {
        at: String,
        author: String,
        thread: String,
    },
}

/// One commit of a revision's trail, as the timeline lists it.
#[derive(Serialize)]
pub struct TimelineCommit {
    /// The full id (what `git show` wants) and the short one (what is read).
    pub id: String,
    pub short: String,
    pub author: String,
    pub at: String,
    pub subject: String,
    #[serde(skip_serializing_if = "String::is_empty")]
    pub body: String,
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub files: Vec<crate::model::CommitFile>,
    /// The repository it is in, for a review of several.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub repo: Option<String>,
}

/// The base of a review: a commit (its short id), or, for a directory, when
/// the snapshot was taken (RFC 3339, UTC).
#[derive(Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
pub enum BaseData {
    Git {
        id: String,
    },
    Files {
        at: String,
    },
    /// A review of several repositories: each one's base commit.
    Workspace {
        repos: Vec<RepoBase>,
    },
}

#[derive(Serialize)]
pub struct RepoBase {
    pub path: String,
    pub id: String,
}

#[derive(Serialize)]
pub struct RevisionData {
    /// The revision's id: what a mark of a file looked at is kept by.
    pub id: String,
    pub label: String,
    /// When the revision was recorded (RFC 3339, UTC). The page writes the
    /// time itself, in the time of whoever is reading it.
    pub at: String,
    /// In the order to show them: the diff's files, then those that only
    /// threads bring in.
    pub files: Vec<FileData>,
    /// Where each thread is in this revision, by thread id.
    pub placements: BTreeMap<String, PlacementData>,
    /// The thread ids in the order of the thread list (review-wide threads
    /// first, then by file and line).
    pub order: Vec<String>,
    /// The diff's files the review leaves out (`settings.ignore`), which
    /// `files` doesn't have: those with no thread on them.
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub ignored: Vec<String>,
    /// A review of several repositories: the ones this revision has, in the
    /// order it has them (empty for a review of one, or of a directory).
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub repos: Vec<RevisionRepo>,
    /// The marks of files looked at that the one the page is served to made
    /// here, by path: what each was when marked (its `sig`), or `null` where
    /// the mark was taken back (see [`crate::model::Viewed`]: the page works
    /// out from these and the earlier revisions' what is looked at). Served
    /// page only.
    #[serde(skip_serializing_if = "BTreeMap::is_empty")]
    pub viewed: BTreeMap<String, Option<String>>,
}

#[derive(Serialize)]
pub struct FileData {
    pub path: String,
    /// The old path of a renamed file.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub old_path: Option<String>,
    /// `modified`, `added`, `deleted`, `renamed`, `binary`, or `context` (not
    /// in the diff: shown for the threads that are on it).
    pub status: &'static str,
    /// What was done to a `binary` file (there are no lines to tell it by):
    /// `added`, `deleted`, `renamed` or `modified`.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub change: Option<&'static str>,
    /// A `binary` file that is a picture: the digests of its two versions
    /// (each where the review holds it and it is a picture), for the page to
    /// show side by side.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub image: Option<ImageVersions>,
    /// A review of several repositories: the directory of the one the file
    /// is in (see [`RevisionRepo`]).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub repo: Option<String>,
    /// What the file is in this revision (its two versions' digests): the page
    /// takes a file marked as looked at for a new one if this changes.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub sig: Option<String>,
    pub hunks: Vec<HunkData>,
    /// The lines the diff leaves out: one place before the first hunk, one
    /// between each two, one after the last (`null` where nothing is left out).
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub gaps: Vec<Option<GapData>>,
}

/// One repository of a revision of a review of several.
#[derive(Serialize)]
pub struct RevisionRepo {
    /// Its directory under the project's (`backend/repo-a`).
    pub path: String,
    /// The commits it is compared from and up to, short.
    pub base: String,
    pub head: String,
    /// What it was compared up to, as asked (a branch, a commit; `HEAD`).
    pub target: String,
    /// Which of the page's colors is this repository's: the same in every
    /// revision, in the order the review first took each one in.
    pub color: usize,
}

/// The two versions of a picture, by digest, where the review holds them.
#[derive(Serialize, Clone, Debug, PartialEq, Eq)]
pub struct ImageVersions {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub old: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub new: Option<String>,
}

/// The most of a picture's bytes an exported page carries, and the most of
/// all of them together: past these, the page says it doesn't have them.
const EMBEDDED_IMAGE_BYTES: usize = 4 * 1024 * 1024;
const EMBEDDED_IMAGES_TOTAL: usize = 32 * 1024 * 1024;

/// A run of lines the diff doesn't show (they are the same on both sides).
#[derive(Serialize)]
pub struct GapData {
    /// How many lines.
    pub n: u32,
    /// The old and the new line number of the first of them.
    pub o: u32,
    pub w: u32,
    /// The lines themselves, as a row's pieces, when the page has them (the
    /// exported page carries some; the served page asks for them).
    #[serde(skip_serializing_if = "Option::is_none")]
    pub t: Option<Vec<Vec<Token>>>,
    /// The lines as plain text, where an exported page has them that way
    /// instead (past what it carries in pieces): to search, and to show
    /// without their colors.
    #[serde(skip_serializing_if = "Option::is_none")]
    pub s: Option<Vec<String>>,
    /// Whether they can be had at all: the text of the file is known.
    #[serde(skip_serializing_if = "std::ops::Not::not")]
    pub x: bool,
}

/// How many of the lines a diff leaves out an exported page carries (so that
/// they can be shown without a server), over all its files and revisions. The
/// smaller places come first, so more of them can be shown.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum ExpandLimit {
    Lines(usize),
    All,
}

impl Default for ExpandLimit {
    fn default() -> Self {
        ExpandLimit::Lines(5000)
    }
}

#[derive(Serialize, Clone)]
pub struct HunkData {
    pub header: String,
    pub rows: Vec<RowData>,
}

#[derive(Serialize, Clone)]
pub struct RowData {
    pub k: &'static str,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub o: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub n: Option<u32>,
    /// The text, as pieces with their kinds (see `tokens`).
    pub t: Vec<Token>,
    /// The words that changed, as `[start, end)` in UTF-16 units of the text
    /// (a removed line and the added line that replaces it; see `words`).
    #[serde(skip_serializing_if = "Vec::is_empty")]
    pub w: Vec<[u32; 2]>,
}

/// Where a thread is in one revision.
#[derive(Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
pub enum PlacementData {
    /// On lines: `start..=end` on `side` (`new` or `old`), and, on a `new`
    /// placement, the old-side lines it also covers (a replaced block).
    /// `color` numbers the thread's color (the page has the palette).
    Line {
        file: String,
        side: &'static str,
        start: u32,
        end: u32,
        #[serde(skip_serializing_if = "Option::is_none")]
        old_range: Option<[u32; 2]>,
        color: usize,
    },
    File {
        file: String,
    },
    Global,
    /// The lines the thread is about are not in this revision: it sits at the
    /// point before line `before` of the new side, with what they said (`was`).
    /// `absence` is `deleted` (removed since), `not-yet` (only in a later
    /// version) or `unknown`.
    Point {
        file: String,
        before: u32,
        absence: &'static str,
        was: Vec<String>,
    },
    /// The versions needed to place it are not held: listed with its file.
    Unplaced {
        file: String,
        was: Vec<String>,
    },
}

/// The model of a whole review, for a page that only shows it.
pub fn view_model(loaded: &crate::bundle::Loaded) -> anyhow::Result<ViewModel> {
    view_model_for(loaded, false)
}

/// The model of a whole review; `interactive` says the page may change it.
pub fn view_model_for(
    loaded: &crate::bundle::Loaded,
    interactive: bool,
) -> anyhow::Result<ViewModel> {
    // The served page asks for the lines a diff leaves out when it wants them.
    let limit = if interactive {
        ExpandLimit::Lines(0)
    } else {
        ExpandLimit::default()
    };
    view_model_with(loaded, interactive, limit)
}

/// The same, with a say in how many of the left-out lines it carries.
pub fn view_model_with(
    loaded: &crate::bundle::Loaded,
    interactive: bool,
    limit: ExpandLimit,
) -> anyhow::Result<ViewModel> {
    let shown = shown_revisions(loaded)?;
    // A review with nothing to show yet (its base is recorded, and nothing
    // since) is a page only while it can take something in.
    if shown.is_empty() && !interactive {
        anyhow::bail!(m("html.no_diff_recorded"));
    }
    let views = revision_views(&shown);
    let threads = build_threads(&loaded.events);
    let blobs = loaded.blobs();
    let leave_out = crate::review::ignore_matcher(&loaded.settings);

    // The latest revision (the one first looked at) gets the lines first.
    let mut budget = match limit {
        ExpandLimit::Lines(n) => n,
        ExpandLimit::All => usize::MAX,
    };
    let mut revisions: Vec<RevisionData> = views
        .iter()
        .zip(&shown)
        .rev()
        .map(|(view, s)| {
            revision_data(
                &threads,
                view,
                &s.label,
                &s.at,
                &blobs,
                &mut budget,
                leave_out.as_ref(),
            )
        })
        .collect();
    revisions.reverse();
    // An exported page has no server to ask for the lines a diff leaves out:
    // what it doesn't carry in pieces, it carries as text (as far as there is
    // room), to be searched and shown -- unless it was asked to carry none.
    if !interactive && !matches!(limit, ExpandLimit::Lines(0)) {
        let mut room = EXPORT_TEXT_MOST;
        for (data, view) in revisions.iter_mut().zip(&views).rev() {
            carry_gap_text(&mut data.files, view, &blobs, &mut room);
        }
    }
    let order = repo_order(loaded);
    for (data, s) in revisions.iter_mut().zip(&shown) {
        data.id = s.revision.id.to_string();
        place_in_repos(data, s.revision, &order);
    }
    let pictures = if interactive {
        BTreeMap::new()
    } else {
        embedded_blobs(&revisions, &blobs)
    };
    let what_happened = timeline(loaded, &shown);
    Ok(ViewModel {
        version: VERSION,
        stamp: stamp(loaded),
        editable: Vec::new(),
        changed: Vec::new(),
        author: None,
        settings: None,
        bundle: None,
        user_settings: None,
        refreshable: false,
        making: false,
        workspace: None,
        app_version: None,
        base: loaded.revisions().next().map(|r| match &r.source {
            crate::model::Source::Git(g) => BaseData::Git {
                id: g.base.chars().take(7).collect(),
            },
            crate::model::Source::Files { .. } => BaseData::Files {
                at: rfc3339(r.created_at),
            },
            crate::model::Source::Workspace(_) => BaseData::Workspace {
                repos: crate::review::repos_of(loaded)
                    .unwrap_or_default()
                    .iter()
                    .map(|repo| RepoBase {
                        path: repo.path.clone(),
                        id: repo.range.base.chars().take(7).collect(),
                    })
                    .collect(),
            },
        }),
        ignore_whitespace: loaded.settings.ignore_whitespace,
        images: if interactive {
            BTreeMap::new()
        } else {
            embedded_images(loaded)
        },
        attachments: if interactive {
            BTreeMap::new()
        } else {
            embedded_files(loaded)
        },
        blobs: pictures,
        attachment_limit: loaded.settings.attachment_limit,
        interactive,
        title: crate::review::title(&loaded.settings).map(str::to_string),
        timeline: what_happened,
        threads: {
            let ids = comment_ids(&loaded.events);
            threads
                .iter()
                .map(|t| thread_data(t, &ids, &loaded.reactions, interactive))
                .collect()
        },
        revisions,
    })
}

/// The model as JSON that is safe to put inside a `<script>` element: no `<`
/// (so no `</script>` or `<!--`), which a JSON string can spell `<`.
pub fn view_model_json(
    loaded: &crate::bundle::Loaded,
    limit: ExpandLimit,
) -> anyhow::Result<String> {
    model_json(&view_model_with(loaded, false, limit)?)
}

/// The same for the served page, which may change the review.
pub fn served_model_json(
    loaded: &crate::bundle::Loaded,
    served: super::Served,
) -> anyhow::Result<String> {
    let mut model = view_model_for(loaded, true)?;
    model.editable = served.editable;
    model.changed = served.changed;
    mark_viewed(&mut model, loaded, &served.author);
    model.author = Some(served.author);
    model.refreshable = served.refreshable;
    model.settings = Some(loaded.settings.clone());
    model.bundle = Some(bundle_info(
        loaded,
        served.bundle_size,
        model.revisions.len(),
    ));
    model.user_settings = Some(crate::user_config::load());
    model.making = served.making;
    model.workspace = served.workspace;
    model.app_version = served.app_version;
    model_json(&model)
}

/// The repositories of a review of several, in the order the review first
/// took each one in: what gives each its color.
fn repo_order(loaded: &crate::bundle::Loaded) -> Vec<String> {
    let mut order: Vec<String> = Vec::new();
    for revision in loaded.revisions() {
        if let crate::model::Source::Workspace(ws) = &revision.source {
            for repo in &ws.repos {
                if !order.contains(&repo.path) {
                    order.push(repo.path.clone());
                }
            }
        }
    }
    order
}

/// A revision of a review of several repositories: which ones it has, and
/// which each file is in. (Nothing for any other review.)
fn place_in_repos(data: &mut RevisionData, revision: &crate::model::Revision, order: &[String]) {
    let crate::model::Source::Workspace(ws) = &revision.source else {
        return;
    };
    let short = |id: &str| id.chars().take(7).collect::<String>();
    data.repos = ws
        .repos
        .iter()
        .map(|r| RevisionRepo {
            path: r.path.clone(),
            base: short(&r.range.base),
            head: short(&r.range.head),
            target: r.target().to_string(),
            color: order.iter().position(|p| *p == r.path).unwrap_or(0),
        })
        .collect();
    for file in &mut data.files {
        file.repo = ws.locate(&file.path).map(|(r, _)| r.path.clone());
    }
}

/// What `author` marked as looked at, put on each revision of the model.
pub fn mark_viewed(model: &mut ViewModel, loaded: &crate::bundle::Loaded, author: &str) {
    for revision in &mut model.revisions {
        revision.viewed = loaded
            .viewed
            .get(&revision.id)
            .and_then(|by| by.get(author))
            .cloned()
            .unwrap_or_default();
    }
}

/// A stamp of the review's log: it differs whenever the log does (a comment
/// added, edited or deleted).
pub fn stamp(loaded: &crate::bundle::Loaded) -> String {
    let mut bytes = serde_json::to_vec(&loaded.events).unwrap_or_default();
    // (What the settings are counts too: another tab that changed one is a change.)
    if loaded.settings != crate::model::Settings::default() {
        bytes.extend(serde_json::to_vec(&loaded.settings).unwrap_or_default());
    }
    if !loaded.reactions.is_empty() {
        bytes.extend(serde_json::to_vec(&loaded.reactions).unwrap_or_default());
    }
    crate::digest::digest(bytes)
}

/// The ids of each thread's replies, in order (a thread's replies have no id
/// of their own in [`Thread`]).
fn comment_ids(events: &[crate::model::Event]) -> BTreeMap<Ulid, Vec<Ulid>> {
    let mut ids: BTreeMap<Ulid, Vec<Ulid>> = BTreeMap::new();
    for event in events {
        if let crate::model::Event::Comment {
            id,
            parent: Some(parent),
            ..
        } = event
        {
            ids.entry(*parent).or_default().push(*id);
        }
    }
    ids
}

fn model_json(model: &ViewModel) -> anyhow::Result<String> {
    let json = serde_json::to_string(model)?;
    Ok(json.replace('<', "\\u003c"))
}

/// One thread as the page has it (after a reply, or a resolve).
pub fn thread_json(loaded: &crate::bundle::Loaded, id: Ulid) -> Option<ThreadData> {
    let ids = comment_ids(&loaded.events);
    build_threads(&loaded.events)
        .iter()
        .find(|t| t.root_id == id)
        .map(|t| thread_data(t, &ids, &loaded.reactions, true))
}

fn thread_data(
    thread: &Thread,
    reply_ids: &BTreeMap<Ulid, Vec<Ulid>>,
    reactions: &crate::model::Reactions,
    with_body: bool,
) -> ThreadData {
    let comment = |id: Ulid, author: &str, at: time::OffsetDateTime, body: &str| CommentData {
        id: id.to_string(),
        author: author.to_string(),
        at: rfc3339(at),
        doc: super::markdown::tree(body),
        deleted: body.is_empty(),
        reactions: reactions.get(&id.to_string()).cloned().unwrap_or_default(),
        body: if with_body {
            body.to_string()
        } else {
            String::new()
        },
    };
    let mut comments = vec![comment(
        thread.root_id,
        &thread.author,
        thread.created_at,
        &thread.body,
    )];
    let ids = reply_ids
        .get(&thread.root_id)
        .map(Vec::as_slice)
        .unwrap_or(&[]);
    comments.extend(
        thread
            .replies
            .iter()
            .zip(ids)
            .map(|(r, id)| comment(*id, &r.author, r.created_at, &r.body)),
    );
    ThreadData {
        id: thread.root_id.to_string(),
        resolved: thread.resolved,
        comments,
    }
}

/// What happened to the review, oldest first, from the event log and the
/// commit store. `shown` is the revisions that have a diff, in the order the
/// tabs put them: a revision the page never shows is left out.
pub(super) fn timeline(loaded: &crate::bundle::Loaded, shown: &[Shown]) -> Vec<TimelineEntry> {
    let mut seen: Vec<&str> = Vec::new();
    let mut out = Vec::new();
    for event in &loaded.events {
        match event {
            Event::Meta { created_at, .. } => out.push(TimelineEntry::Started {
                at: rfc3339(*created_at),
            }),
            Event::Revision(r) => {
                let Some(rev) = shown.iter().position(|s| s.revision.id == r.id) else {
                    continue;
                };
                // What this revision brought: its trail, less everything a
                // revision before it already had.
                let brought: Vec<TimelineCommit> = r
                    .commits
                    .iter()
                    .filter(|id| !seen.contains(&id.as_str()))
                    .filter_map(|id| {
                        let about = loaded.commits.get(id)?;
                        Some(TimelineCommit {
                            id: id.clone(),
                            short: id.chars().take(7).collect(),
                            repo: about.repo.clone(),
                            author: about.author.clone(),
                            at: rfc3339_local(about.at),
                            subject: about.subject.clone(),
                            body: about.body.clone(),
                            files: about.files.clone(),
                        })
                    })
                    .collect();
                seen.extend(r.commits.iter().map(String::as_str));
                out.push(TimelineEntry::Revision {
                    at: rfc3339(r.created_at),
                    rev,
                    label: shown[rev].label.clone(),
                    commits: brought,
                });
            }
            Event::Comment {
                id,
                parent,
                author,
                created_at,
                ..
            } => out.push(TimelineEntry::Comment {
                at: rfc3339(*created_at),
                author: author.clone(),
                // Threading is flat: a reply names its thread's first
                // comment, and a first comment is its own thread.
                thread: parent.unwrap_or(*id).to_string(),
                reply: parent.is_some(),
                comment: id.to_string(),
            }),
            Event::Resolve {
                parent,
                author,
                created_at,
            } => out.push(TimelineEntry::Resolved {
                at: rfc3339(*created_at),
                author: author.clone(),
                thread: parent.to_string(),
            }),
            Event::Reopen {
                parent,
                author,
                created_at,
            } => out.push(TimelineEntry::Reopened {
                at: rfc3339(*created_at),
                author: author.clone(),
                thread: parent.to_string(),
            }),
            _ => {}
        }
    }
    out
}

/// A commit's time as it was written, keeping the offset of whoever wrote it
/// (the page shows it in the reader's own time either way).
fn rfc3339_local(at: time::OffsetDateTime) -> String {
    use time::format_description::well_known::Rfc3339;
    at.format(&Rfc3339).unwrap_or_default()
}

pub(super) fn rfc3339(at: time::OffsetDateTime) -> String {
    use time::format_description::well_known::Rfc3339;
    at.to_offset(time::UtcOffset::UTC)
        .format(&Rfc3339)
        .unwrap_or_default()
}

fn revision_data(
    threads: &[Thread],
    view: &RevisionView,
    label: &str,
    at: &str,
    blobs: &crate::digest::Blobs,
    budget: &mut usize,
    leave_out: Option<&ignore::gitignore::Gitignore>,
) -> RevisionData {
    let placed = place(threads, view, blobs);
    let in_diff: std::collections::HashSet<String> = view.diff.files.iter().map(file_key).collect();
    let syntax_set = &*SYNTAXES;

    let mut files: Vec<FileData> = placed
        .file_order
        .iter()
        .map(|key| {
            let file_diff = anchor::find_file(&placed.diff, key);
            let syntax = guess_syntax(key, syntax_set);
            let hunks = file_diff
                .map(|f| {
                    f.hunks
                        .iter()
                        .map(|hunk| hunk_data(hunk, syntax, syntax_set))
                        .collect()
                })
                .unwrap_or_default();
            let gaps = match file_diff {
                Some(f) if !f.is_binary => gaps_of(&f.hunks, new_text(view, blobs, key)),
                _ => Vec::new(),
            };
            FileData {
                path: key.clone(),
                old_path: file_diff
                    .filter(|f| f.is_rename)
                    .and_then(|f| f.old_path.clone()),
                status: file_status(file_diff, in_diff.contains(key)),
                change: file_diff
                    .filter(|f| f.is_binary && in_diff.contains(key))
                    .map(binary_change),
                image: file_diff
                    .filter(|f| f.is_binary)
                    .and_then(|_| image_versions(view.files, key, blobs)),
                sig: file_sig(view.files, key),
                repo: None,
                hunks,
                gaps,
            }
        })
        .collect();

    let mut placements = BTreeMap::new();
    for (thread, placement) in threads.iter().zip(&placed.placements) {
        let color = placed.marks.color_of.get(&thread.root_id).copied();
        placements.insert(
            thread.root_id.to_string(),
            placement_data(placement, color, placed.marks.was.get(&thread.root_id)),
        );
    }
    // What the review leaves out: a file of the diff the settings name, with
    // no thread on it (a thread is never hidden with its file).
    let mut ignored = Vec::new();
    if let Some(matcher) = leave_out {
        let threaded: std::collections::HashSet<&str> =
            placements.values().filter_map(placement_file).collect();
        files.retain(|f| {
            let out = f.status != "context"
                && !threaded.contains(f.path.as_str())
                && crate::review::is_ignored(matcher, &f.path);
            if out {
                ignored.push(f.path.clone());
            }
            !out
        });
    }
    carry_gap_lines(&mut files, view, blobs, syntax_set, budget);
    let order = ordered_threads(threads, &placed.file_order, &placed.marks)
        .iter()
        .map(|t| t.root_id.to_string())
        .collect();
    RevisionData {
        id: String::new(),
        label: label.to_string(),
        at: at.to_string(),
        files,
        placements,
        order,
        ignored,
        repos: Vec::new(),
        viewed: BTreeMap::new(),
    }
}

/// The file a thread is placed in, if it is in one.
fn placement_file(p: &PlacementData) -> Option<&str> {
    match p {
        PlacementData::Global => None,
        PlacementData::Line { file, .. }
        | PlacementData::File { file, .. }
        | PlacementData::Point { file, .. }
        | PlacementData::Unplaced { file, .. } => Some(file),
    }
}

/// The images the comments refer to, as `data:` addresses by id.
fn embedded_images(loaded: &crate::bundle::Loaded) -> BTreeMap<String, String> {
    let mut images = BTreeMap::new();
    for event in &loaded.events {
        let crate::model::Event::Comment { body, .. } = event else {
            continue;
        };
        for id in crate::image::ids_in(body) {
            if images.contains_key(&id) {
                continue;
            }
            if let Some(bytes) = loaded.image(&id)
                && let Ok(mime) = crate::image::kind(bytes)
            {
                images.insert(id, crate::image::data_uri(mime, bytes));
            }
        }
    }
    images
}

/// The other files the comments refer to, as `data:` addresses by id.
fn embedded_files(loaded: &crate::bundle::Loaded) -> BTreeMap<String, String> {
    let mut files = BTreeMap::new();
    for event in &loaded.events {
        let crate::model::Event::Comment { body, .. } = event else {
            continue;
        };
        for id in crate::image::file_ids_in(body) {
            if !files.contains_key(&id)
                && let Some(bytes) = loaded.attachment(&id)
            {
                files.insert(
                    id,
                    crate::image::data_uri("application/octet-stream", bytes),
                );
            }
        }
    }
    files
}

/// The digests of a file's two versions, as one string (`None` for a file that
/// is not in the diff).
/// The versions of a binary file that are pictures the review holds.
fn image_versions(
    files: &[crate::model::FileDigest],
    path: &str,
    blobs: &crate::digest::Blobs,
) -> Option<ImageVersions> {
    let picture = |side: Side| {
        let digest = anchor::digest_for(files, path, side)?;
        let bytes = blobs.bytes(digest)?;
        crate::image::kind(bytes).ok().map(|_| digest.to_string())
    };
    let versions = ImageVersions {
        old: picture(Side::Old),
        new: picture(Side::New),
    };
    (versions.old.is_some() || versions.new.is_some()).then_some(versions)
}

/// The pictures the revisions' files are, as `data:` addresses, for a page
/// that has nowhere to ask for them. The biggest are left out first, past
/// the room a page is given for them.
fn embedded_blobs(
    revisions: &[RevisionData],
    blobs: &crate::digest::Blobs,
) -> BTreeMap<String, String> {
    let mut wanted: Vec<&str> = revisions
        .iter()
        .flat_map(|r| r.files.iter())
        .filter_map(|f| f.image.as_ref())
        .flat_map(|i| [i.old.as_deref(), i.new.as_deref()])
        .flatten()
        .collect();
    wanted.sort_unstable();
    wanted.dedup();
    let mut sized: Vec<(&str, &[u8])> = wanted
        .into_iter()
        .filter_map(|d| Some((d, blobs.bytes(d)?)))
        .filter(|(_, b)| b.len() <= EMBEDDED_IMAGE_BYTES)
        .collect();
    sized.sort_by_key(|(_, b)| b.len());
    let mut out = BTreeMap::new();
    let mut total = 0;
    for (digest, bytes) in sized {
        if total + bytes.len() > EMBEDDED_IMAGES_TOTAL {
            break;
        }
        if let Ok(mime) = crate::image::kind(bytes) {
            total += bytes.len();
            out.insert(digest.to_string(), crate::image::data_uri(mime, bytes));
        }
    }
    out
}

fn file_sig(files: &[crate::model::FileDigest], path: &str) -> Option<String> {
    let old = anchor::digest_for(files, path, Side::Old);
    let new = anchor::digest_for(files, path, Side::New);
    if old.is_none() && new.is_none() {
        return None;
    }
    Some(format!("{}|{}", old.unwrap_or(""), new.unwrap_or("")))
}

/// What a bundle holds: for the model of the served page.
pub fn bundle_info(loaded: &crate::bundle::Loaded, size: u64, revisions: usize) -> BundleInfo {
    let (images, image_bytes) = loaded.image_stats();
    let (files, file_bytes) = loaded.attachment_stats();
    let listed = |kind: &'static str, id: &str, bytes: &[u8]| AttachedData {
        id: id.to_string(),
        kind,
        media_type: (kind == "image")
            .then(|| crate::image::kind(bytes).ok())
            .flatten(),
        size: bytes.len() as u64,
        name: loaded.attached.get(id).and_then(|about| about.name.clone()),
    };
    let mut attachments: Vec<AttachedData> = loaded
        .images()
        .map(|(id, bytes)| listed("image", id, bytes))
        .chain(
            loaded
                .attachments()
                .map(|(id, bytes)| listed("file", id, bytes)),
        )
        .collect();
    // Biggest first: the page lists them this way (with the unused ones it
    // works out first), so the ones worth clearing out are at the top.
    attachments.sort_by(|a, b| b.size.cmp(&a.size).then_with(|| a.id.cmp(&b.id)));
    BundleInfo {
        size,
        revisions,
        images: Count {
            count: images,
            bytes: image_bytes,
        },
        files: Count {
            count: files,
            bytes: file_bytes,
        },
        attachments,
    }
}

/// What the revision `to` looks like when compared with the revision `from`
/// (an earlier one) instead of with the base: the files the two revisions
/// changed, as they were in `from` and as they are in `to`. Only for looking:
/// nothing is recorded, and what is drawn is `to`'s own text on the new side.
/// The texts come from what the bundle holds (a file a revision doesn't touch
/// is as it was in the base, which the other revision's diff has).
pub fn compare_data(
    loaded: &crate::bundle::Loaded,
    to: usize,
    from: usize,
) -> anyhow::Result<RevisionData> {
    let shown = shown_revisions(loaded)?;
    if from >= to || to >= shown.len() {
        anyhow::bail!(m("html.compare_missing_revisions"));
    }
    let (before, after) = (&shown[from], &shown[to]);
    let blobs = loaded.blobs();
    let entry = |files: &'_ [crate::model::FileDigest], path: &str| {
        files
            .iter()
            .find(|f| f.new_path.as_deref() == Some(path))
            .or_else(|| files.iter().find(|f| f.old_path.as_deref() == Some(path)))
            .cloned()
    };
    let mut paths: std::collections::BTreeSet<String> = std::collections::BTreeSet::new();
    for f in before.revision.files.iter().chain(&after.revision.files) {
        if let Some(p) = f.new_path.as_ref().or(f.old_path.as_ref()) {
            paths.insert(p.clone());
        }
    }
    // The text of a file in one revision: what that revision's diff says it
    // became, or, if the diff doesn't touch it, what the other one says it was
    // (the base). `Some(None)` is a file that isn't there; `None`, one whose
    // text is not held (or not text).
    let text_in = |own: &[crate::model::FileDigest],
                   other: &[crate::model::FileDigest],
                   path: &str|
     -> Option<Option<Vec<u8>>> {
        let digest = match entry(own, path) {
            Some(e) => e.new,
            None => entry(other, path)?.old,
        };
        match digest {
            None => Some(None),
            Some(d) => blobs.text(&d).map(|t| Some(t.as_bytes().to_vec())),
        }
    };
    let (mut old_tree, mut new_tree) = (crate::files::Tree::new(), crate::files::Tree::new());
    for path in &paths {
        let old = text_in(&before.revision.files, &after.revision.files, path);
        let new = text_in(&after.revision.files, &before.revision.files, path);
        let (Some(old), Some(new)) = (old, new) else {
            continue;
        };
        if let Some(bytes) = old {
            old_tree.insert(path.clone(), bytes);
        }
        if let Some(bytes) = new {
            new_tree.insert(path.clone(), bytes);
        }
    }
    let (text, files) = crate::files::diff_trees(&old_tree, &new_tree);
    let diff = crate::diff::parse(&text).map_err(|e| anyhow::anyhow!("{e}"))?;
    let label = format!("{} → {}", before.label, after.label);
    let view = RevisionView {
        label: label.clone(),
        diff: &diff,
        files: &files,
        tree: &after.tree,
    };
    let threads = build_threads(&loaded.events);
    let mut budget = 0;
    let mut data = revision_data(
        &threads,
        &view,
        &label,
        &after.at,
        &blobs,
        &mut budget,
        crate::review::ignore_matcher(&loaded.settings).as_ref(),
    );
    data.id = after.revision.id.to_string();
    place_in_repos(&mut data, after.revision, &repo_order(loaded));
    Ok(data)
}

/// What a change to a file did to it, whatever it is that is in it.
fn binary_change(f: &FileDiff) -> &'static str {
    if f.new_path.is_none() {
        "deleted"
    } else if f.old_path.is_none() {
        "added"
    } else if f.is_rename {
        "renamed"
    } else {
        "modified"
    }
}

pub(super) fn file_status(file: Option<&FileDiff>, in_diff: bool) -> &'static str {
    let Some(f) = file.filter(|_| in_diff) else {
        return "context";
    };
    if f.is_binary {
        "binary"
    } else {
        binary_change(f)
    }
}

/// The hunks that were worked out (coloring a file is by far the most of the
/// work of the model, and what is reviewed doesn't change: a comment added
/// leaves the code as it was), by what a hunk is made of.
static HUNKS: std::sync::LazyLock<std::sync::Mutex<std::collections::HashMap<String, HunkData>>> =
    std::sync::LazyLock::new(Default::default);

/// How many hunks are kept: past it they are let go of (and worked out again
/// when they are asked for).
const KEPT_HUNKS: usize = 20_000;

fn hunk_data(hunk: &Hunk, syntax: &SyntaxReference, syntax_set: &SyntaxSet) -> HunkData {
    // Everything the result depends on: the syntax, and the hunk's header and lines.
    let mut key = Vec::new();
    key.extend_from_slice(syntax.name.as_bytes());
    key.push(0);
    key.extend_from_slice(
        format!(
            "{} {} {} {} {:?}",
            hunk.old_start, hunk.old_lines, hunk.new_start, hunk.new_lines, hunk.section_heading
        )
        .as_bytes(),
    );
    for line in &hunk.lines {
        key.push(0);
        key.extend_from_slice(
            format!("{:?} {:?} {:?} ", line.kind, line.old_line, line.new_line).as_bytes(),
        );
        key.extend_from_slice(line.content.as_bytes());
    }
    let key = crate::digest::digest(&key);
    if let Some(done) = HUNKS.lock().ok().and_then(|kept| kept.get(&key).cloned()) {
        return done;
    }
    let done = make_hunk_data(hunk, syntax, syntax_set);
    if let Ok(mut kept) = HUNKS.lock() {
        if kept.len() >= KEPT_HUNKS {
            kept.clear();
        }
        kept.insert(key, done.clone());
    }
    done
}

fn make_hunk_data(hunk: &Hunk, syntax: &SyntaxReference, syntax_set: &SyntaxSet) -> HunkData {
    // Each hunk is read from its start.
    let mut tokenizer = Tokenizer::new(syntax, syntax_set);
    let mut rows: Vec<RowData> = hunk
        .lines
        .iter()
        .map(|line| RowData {
            k: match line.kind {
                LineKind::Context => "c",
                LineKind::Added => "a",
                LineKind::Removed => "d",
            },
            o: line.old_line,
            n: line.new_line,
            t: tokenizer.line(&line.content),
            w: Vec::new(),
        })
        .collect();
    mark_words(hunk, &mut rows);
    HunkData {
        header: format!(
            "@@ -{},{} +{},{} @@ {}",
            hunk.old_start,
            hunk.old_lines,
            hunk.new_start,
            hunk.new_lines,
            hunk.section_heading.as_deref().unwrap_or("")
        ),
        rows,
    }
}

/// Marks the words that changed in each removed line and the added line that
/// takes its place: a run of removed lines is paired, in order, with the run of
/// added lines after it (as the side by side layout puts them next to each
/// other).
fn mark_words(hunk: &Hunk, rows: &mut [RowData]) {
    let lines = &hunk.lines;
    let mut i = 0;
    while i < lines.len() {
        if lines[i].kind != LineKind::Removed {
            i += 1;
            continue;
        }
        let removed_start = i;
        while i < lines.len() && lines[i].kind == LineKind::Removed {
            i += 1;
        }
        let added_start = i;
        while i < lines.len() && lines[i].kind == LineKind::Added {
            i += 1;
        }
        for k in 0..(added_start - removed_start).min(i - added_start) {
            let (r, a) = (removed_start + k, added_start + k);
            if let Some((old, new)) = super::words::changed(&lines[r].content, &lines[a].content) {
                rows[r].w = old;
                rows[a].w = new;
            }
        }
    }
}

/// The text of a file as this revision has it (its new side), if the bundle
/// holds it.
fn new_text<'a>(
    view: &RevisionView,
    blobs: &crate::digest::Blobs<'a>,
    path: &str,
) -> Option<&'a str> {
    let digest = view
        .files
        .iter()
        .find(|f| f.new_path.as_deref() == Some(path))?
        .new
        .as_deref()?;
    blobs.text(digest)
}

/// The number of a hunk's first and last line on a side, and of the line
/// after it: a hunk with no lines on a side (`,0`) sits after the line its
/// number names.
fn after(start: u32, len: u32) -> u32 {
    if len == 0 { start + 1 } else { start + len }
}

fn first_of(start: u32, len: u32) -> u32 {
    if len == 0 { start + 1 } else { start }
}

/// The places the hunks leave out: before the first, between, after the last
/// (which needs the text, to know where the file ends).
fn gaps_of(hunks: &[Hunk], text: Option<&str>) -> Vec<Option<GapData>> {
    let total = text.map(|t| t.lines().count() as u32);
    let gap = |old: u32, new: u32, n: u32| {
        (n > 0).then_some(GapData {
            n,
            o: old,
            w: new,
            t: None,
            s: None,
            x: text.is_some(),
        })
    };
    if hunks.is_empty() {
        // A file in the diff with nothing of it shown: it was renamed, and
        // that is all. The whole of it is then one place the diff leaves out,
        // so it opens like any other -- otherwise there is no way to it at
        // all (the tree of other files lists only what the diff doesn't have).
        return match total.and_then(|t| gap(1, 1, t)) {
            Some(whole) => vec![Some(whole)],
            None => Vec::new(),
        };
    }
    let mut out = Vec::with_capacity(hunks.len() + 1);
    let first = &hunks[0];
    out.push(gap(1, 1, first_of(first.new_start, first.new_lines) - 1));
    for pair in hunks.windows(2) {
        let (a, b) = (&pair[0], &pair[1]);
        let (old, new) = (
            after(a.old_start, a.old_lines),
            after(a.new_start, a.new_lines),
        );
        let n = first_of(b.new_start, b.new_lines).saturating_sub(new);
        out.push(gap(old, new, n));
    }
    let last = &hunks[hunks.len() - 1];
    let (old, new) = (
        after(last.old_start, last.old_lines),
        after(last.new_start, last.new_lines),
    );
    out.push(total.and_then(|t| gap(old, new, (t + 1).saturating_sub(new))));
    if out.iter().all(Option::is_none) {
        return Vec::new();
    }
    out
}

/// Puts the lines of the smallest places into the files, while the budget
/// lasts.
fn carry_gap_lines(
    files: &mut [FileData],
    view: &RevisionView,
    blobs: &crate::digest::Blobs,
    syntax_set: &SyntaxSet,
    budget: &mut usize,
) {
    if *budget == 0 {
        return;
    }
    let mut places: Vec<(u32, usize, usize)> = Vec::new();
    for (f, file) in files.iter().enumerate() {
        for (g, gap) in file.gaps.iter().enumerate() {
            if let Some(gap) = gap.as_ref().filter(|g| g.x) {
                places.push((gap.n, f, g));
            }
        }
    }
    places.sort();
    for (n, f, g) in places {
        if n as usize > *budget {
            break;
        }
        let path = files[f].path.clone();
        let Some(text) = new_text(view, blobs, &path) else {
            continue;
        };
        let Some(gap) = files[f].gaps[g].as_mut() else {
            continue;
        };
        let lines: Vec<&str> = text
            .lines()
            .skip(gap.w as usize - 1)
            .take(n as usize)
            .collect();
        let mut tokenizer = Tokenizer::new(guess_syntax(&path, syntax_set), syntax_set);
        gap.t = Some(lines.iter().map(|l| tokenizer.line(l)).collect());
        *budget = budget.saturating_sub(n as usize);
    }
}

/// A line of a file that what is searched for may be in.
#[derive(Serialize, Debug, PartialEq, Eq)]
pub struct FoundLine {
    pub path: String,
    /// Its number on the new side.
    pub line: u32,
    pub text: String,
}

/// The most lines a search answers with (unless asked for all).
const SEARCH_LINES_MOST: usize = 5000;

/// How long a search may take: past that, it answers with what it has found
/// (so that a large tree, or a text in nearly every line, can't hold the
/// server). Asked for all, it may take longer.
const SEARCH_TIME: std::time::Duration = std::time::Duration::from_secs(5);
const SEARCH_ALL_TIME: std::time::Duration = std::time::Duration::from_secs(30);

/// How many files outside the diff are read at a time (from git, in one go).
const SEARCH_READ_AT_ONCE: usize = 500;

/// What a search of the files found (see `search_lines`).
#[derive(Serialize, Debug, Default, PartialEq, Eq)]
pub struct SearchFound {
    /// Lines of the files named.
    pub lines: Vec<FoundLine>,
    /// Lines of the files the revision has that the page doesn't show (with
    /// `others`).
    pub others: Vec<FoundLine>,
    /// Those files whose path has it in it.
    pub names: Vec<String>,
    /// Whether some were left out (past the most, or the time).
    pub cut: bool,
}

/// Looks for `q` in the lines of `text` (`lower`: it lower-cased, unless
/// `case`), adding each line found to `out`: whether there were more than
/// `most`.
fn search_text(
    path: &str,
    text: &str,
    q: &str,
    lower: &str,
    case: bool,
    most: usize,
    out: &mut Vec<FoundLine>,
) -> bool {
    for (i, line) in text.lines().enumerate() {
        let found = if case {
            line.contains(q)
        } else {
            line.to_lowercase().contains(lower)
        };
        if found {
            if out.len() >= most {
                return true;
            }
            out.push(FoundLine {
                path: path.to_string(),
                line: i as u32 + 1,
                text: line.to_string(),
            });
        }
    }
    false
}

/// What a search is for, and how far it goes.
pub struct SearchAsked<'a> {
    pub q: &'a str,
    /// Whether `A` and `a` are told apart.
    pub case: bool,
    /// Every line, not only the first so many (for as long as it may take).
    pub all: bool,
    /// The files the page doesn't show too.
    pub others: bool,
    /// Whether the files the review's settings leave out (`ignore`) are
    /// left out of those as well.
    pub ignore: bool,
    /// Files of the diff the page left out (as the settings say), to search
    /// when they aren't left out (`ignore` false), with the others or not.
    pub also: &'a [String],
}

/// The lines of the files `paths` (as revision `revision` has them, new side)
/// that have `q` in them (upper and lower case alike, unless `case`): for the
/// page to search what the diffs leave out. With `others`, those of the
/// files the revision has besides (see `other_files`) too, and which of them
/// have it in their path. The page says, itself, where in a line it is (and
/// so whether it is there at all, as it reads case).
/// Up to `SEARCH_LINES_MOST` lines in all, for as long as `SEARCH_TIME`; or,
/// with `all`, as many as `SEARCH_ALL_TIME` finds.
pub fn search_lines(
    loaded: &crate::bundle::Loaded,
    revision: usize,
    paths: &[String],
    asked: &SearchAsked,
    git: Option<&dyn CommitFiles>,
) -> SearchFound {
    let SearchAsked {
        q,
        case,
        all,
        others,
        ignore,
        also,
    } = *asked;
    let mut out = SearchFound::default();
    if q.is_empty() {
        return out;
    }
    let Ok(mut files) = FileReader::new(loaded, revision, git) else {
        return out;
    };
    let until = std::time::Instant::now() + if all { SEARCH_ALL_TIME } else { SEARCH_TIME };
    let most = if all { usize::MAX } else { SEARCH_LINES_MOST };
    let lower = q.to_lowercase();
    let has = |text: &str| {
        if case {
            text.contains(q)
        } else {
            text.to_lowercase().contains(&lower)
        }
    };
    for path in paths {
        if std::time::Instant::now() > until {
            out.cut = true;
            return out;
        }
        let Ok(text) = files.text(path) else {
            continue;
        };
        if search_text(path, &text, q, &lower, case, most, &mut out.lines) {
            out.cut = true;
            return out;
        }
    }
    // The files besides (`others`), as the review's settings say: the files
    // it leaves out, out; or, asked not to, in, and the diff's own left out
    // among them (those even when the others aren't asked for: they are the
    // diff's).
    let mut rest = if others {
        other_files(loaded, revision, git).unwrap_or_default()
    } else {
        Vec::new()
    };
    if ignore {
        if let Some(matcher) = crate::review::ignore_matcher(&loaded.settings) {
            rest.retain(|p| !crate::review::is_ignored(&matcher, p));
        }
    } else {
        rest.extend(also.iter().cloned());
        rest.sort();
        rest.dedup();
    }
    out.names = rest.iter().filter(|p| has(p)).cloned().collect();
    for part in rest.chunks(SEARCH_READ_AT_ONCE) {
        if std::time::Instant::now() > until {
            out.cut = true;
            return out;
        }
        for (path, bytes) in part.iter().zip(files.read_many(part)) {
            let Some(text) = bytes.and_then(|b| String::from_utf8(b).ok()) else {
                continue;
            };
            let left = most.saturating_sub(out.lines.len());
            if search_text(path, &text, q, &lower, case, left, &mut out.others) {
                out.cut = true;
                return out;
            }
        }
    }
    out
}

/// How much of the lines a diff leaves out an exported page carries as plain
/// text, over all its revisions (bytes).
const EXPORT_TEXT_MOST: usize = 16 * 1024 * 1024;

/// The lines a diff leaves out that a page doesn't carry in pieces, as text
/// (`GapData::s`), place by place, for as long as `room` (bytes) lasts.
fn carry_gap_text(
    files: &mut [FileData],
    view: &RevisionView,
    blobs: &crate::digest::Blobs,
    room: &mut usize,
) {
    for file in files.iter_mut() {
        let path = file.path.clone();
        let mut text: Option<String> = None;
        for gap in file.gaps.iter_mut().flatten() {
            if gap.t.is_some() || !gap.x || *room == 0 {
                continue;
            }
            if text.is_none() {
                text = new_text(view, blobs, &path).map(str::to_string);
            }
            let Some(text) = text.as_deref() else {
                break;
            };
            let lines: Vec<String> = text
                .lines()
                .skip(gap.w as usize - 1)
                .take(gap.n as usize)
                .map(str::to_string)
                .collect();
            let size: usize = lines.iter().map(|l| l.len() + 1).sum();
            if size > *room {
                *room = 0;
                return;
            }
            *room -= size;
            gap.s = Some(lines);
        }
    }
}

/// `count` lines of the file from line `from` (1-based) as the pieces of each,
/// for the served page to show what a diff leaves out.
pub fn lines_json(
    loaded: &crate::bundle::Loaded,
    revision: usize,
    path: &str,
    from: usize,
    count: usize,
    git: Option<&dyn CommitFiles>,
) -> Result<Vec<Vec<Token>>, String> {
    let text = stored_text(loaded, revision, path, git)?;
    let syntax_set = &*SYNTAXES;
    let mut tokenizer = Tokenizer::new(guess_syntax(path, syntax_set), syntax_set);
    Ok(text
        .lines()
        .skip(from.max(1) - 1)
        .take(count.min(2000))
        .map(|l| tokenizer.line(l))
        .collect())
}

fn placement_data(
    placement: &Placement,
    color: Option<usize>,
    was: Option<&Vec<String>>,
) -> PlacementData {
    match placement {
        Placement::Global => PlacementData::Global,
        Placement::File(file) => PlacementData::File { file: file.clone() },
        Placement::Line {
            file,
            side,
            line_start,
            line_end,
            old_range,
        } => PlacementData::Line {
            file: file.clone(),
            side: if *side == Side::Old { "old" } else { "new" },
            start: *line_start,
            end: *line_end,
            old_range: old_range.map(|(a, b)| [a, b]),
            color: color.unwrap_or(0),
        },
        Placement::Point {
            file,
            before,
            was,
            kind,
        } => PlacementData::Point {
            file: file.clone(),
            before: *before,
            absence: match kind {
                anchor::Absence::Deleted => "deleted",
                anchor::Absence::NotYet => "not-yet",
                anchor::Absence::Unknown => "unknown",
            },
            was: was.clone(),
        },
        Placement::Unplaced { file } => PlacementData::Unplaced {
            file: file.clone(),
            was: was.cloned().unwrap_or_default(),
        },
    }
}

// ---- other files, for the client page ----------------------------------------

/// The list of other files as JSON: `entries` (`{dir, path, name, count}` or
/// `{file, path, name}`), `message`, `note`, `more`.
pub fn tree_json(
    loaded: &crate::bundle::Loaded,
    revision: usize,
    dir: &str,
    query: &str,
    git: Option<&dyn CommitFiles>,
) -> Option<serde_json::Value> {
    let data = tree_data(loaded, revision, dir, query, git)?;
    let entries: Vec<serde_json::Value> = data
        .items
        .iter()
        .map(|item| match item {
            TreeItem::Dir { path, name, count } => {
                serde_json::json!({ "kind": "dir", "path": path, "name": name, "count": count })
            }
            TreeItem::File { path, label } => {
                serde_json::json!({ "kind": "file", "path": path, "name": label })
            }
        })
        .collect();
    Some(serde_json::json!({
        "entries": entries,
        "message": data.message,
        "note": data.note,
        "more": data.more,
    }))
}

/// A file opened to look at, as the client page draws one: its first lines
/// as a hunk of unchanged lines, how many lines it has, and where the next
/// lines start (`null` at the end).
#[derive(Serialize)]
pub struct OpenedData {
    pub path: String,
    pub total: usize,
    pub hunks: Vec<HunkData>,
    pub next: Option<usize>,
}

fn context_hunk_data(path: &str, text: &str, from: usize) -> (HunkData, Option<usize>) {
    let (hunk, next) = context_chunk(text, from);
    let syntax_set = &*SYNTAXES;
    let syntax = guess_syntax(path, syntax_set);
    (hunk_data(&hunk, syntax, syntax_set), next)
}

pub fn opened_data(
    loaded: &crate::bundle::Loaded,
    revision: usize,
    path: &str,
    git: Option<&dyn CommitFiles>,
) -> Result<OpenedData, String> {
    let text = stored_text(loaded, revision, path, git)?;
    let (hunk, next) = context_hunk_data(path, &text, 1);
    Ok(OpenedData {
        path: path.to_string(),
        total: text.lines().count(),
        hunks: vec![hunk],
        next,
    })
}

/// The next lines of an opened file, from line `from`.
pub fn chunk_data(
    loaded: &crate::bundle::Loaded,
    revision: usize,
    path: &str,
    from: usize,
    git: Option<&dyn CommitFiles>,
) -> Result<(HunkData, Option<usize>), String> {
    let text = stored_text(loaded, revision, path, git)?;
    Ok(context_hunk_data(path, &text, from))
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diff::DiffLine;

    fn line(kind: LineKind, content: &str, old: Option<u32>, new: Option<u32>) -> DiffLine {
        DiffLine {
            kind,
            content: content.into(),
            old_line: old,
            new_line: new,
            no_newline_at_eof: false,
        }
    }

    fn hunk(lines: Vec<DiffLine>) -> Hunk {
        Hunk {
            old_start: 1,
            old_lines: 0,
            new_start: 1,
            new_lines: 0,
            section_heading: None,
            lines,
        }
    }

    fn data(h: &Hunk) -> HunkData {
        let syntax_set = &*SYNTAXES;
        hunk_data(h, guess_syntax("a.txt", syntax_set), syntax_set)
    }

    #[test]
    fn a_removed_line_and_the_added_line_after_it_say_which_words_changed() {
        let h = hunk(vec![
            line(LineKind::Context, "same", Some(1), Some(1)),
            line(LineKind::Removed, "type=sha,format=long", Some(2), None),
            line(LineKind::Added, "type=sha,format=short", None, Some(2)),
            line(LineKind::Context, "same", Some(3), Some(3)),
        ]);
        let d = data(&h);
        assert!(d.rows[0].w.is_empty() && d.rows[3].w.is_empty());
        assert_eq!(d.rows[1].w, vec![[16, 20]]);
        assert_eq!(d.rows[2].w, vec![[16, 21]]);
    }

    #[test]
    fn runs_are_paired_in_order_and_an_unpaired_line_has_no_words() {
        let h = hunk(vec![
            line(LineKind::Removed, "call(alpha, one)", Some(1), None),
            line(LineKind::Removed, "call(beta, two)", Some(2), None),
            line(LineKind::Removed, "gone entirely", Some(3), None),
            line(LineKind::Added, "call(alpha, uno)", None, Some(1)),
            line(LineKind::Added, "call(beta, dos)", None, Some(2)),
        ]);
        let d = data(&h);
        assert_eq!(d.rows[0].w, vec![[12, 15]]);
        assert_eq!(d.rows[3].w, vec![[12, 15]]);
        assert_eq!(d.rows[1].w, vec![[11, 14]]);
        assert!(d.rows[2].w.is_empty(), "no line to compare with");
        // Lines that are only added, or only removed, have nothing to compare.
        let h = hunk(vec![line(LineKind::Added, "new", None, Some(1))]);
        assert!(data(&h).rows[0].w.is_empty());
    }

    #[test]
    fn a_binary_file_says_whether_it_was_added_deleted_renamed_or_changed() {
        let diff = crate::diff::parse(
            "diff --git a/new.bin b/new.bin\nBinary files /dev/null and b/new.bin differ\n\
             diff --git a/gone.bin b/gone.bin\nBinary files a/gone.bin and /dev/null differ\n\
             diff --git a/same.bin b/same.bin\nBinary files a/same.bin and b/same.bin differ\n",
        )
        .unwrap();
        let changes: Vec<_> = diff.files.iter().map(binary_change).collect();
        assert_eq!(changes, ["added", "deleted", "modified"]);
        assert!(
            diff.files
                .iter()
                .all(|f| file_status(Some(f), true) == "binary")
        );
    }

    #[test]
    fn a_hunk_that_was_worked_out_is_kept_and_only_the_same_hunk_gets_it_back() {
        let json = |h: &HunkData| serde_json::to_string(h).unwrap();
        let syntax_set = &*SYNTAXES;
        let fresh =
            |h: &Hunk, name: &str| make_hunk_data(h, guess_syntax(name, syntax_set), syntax_set);
        let colored =
            |h: &Hunk, name: &str| hunk_data(h, guess_syntax(name, syntax_set), syntax_set);
        let a = hunk(vec![line(
            LineKind::Added,
            "let kept = 1; // one",
            None,
            Some(1),
        )]);
        for _ in 0..2 {
            assert_eq!(json(&colored(&a, "k.rs")), json(&fresh(&a, "k.rs")));
        }
        // Another text, another syntax or another position is another hunk.
        let b = hunk(vec![line(
            LineKind::Added,
            "let kept = 2; // one",
            None,
            Some(1),
        )]);
        assert_eq!(json(&colored(&b, "k.rs")), json(&fresh(&b, "k.rs")));
        assert_ne!(json(&colored(&a, "k.rs")), json(&colored(&b, "k.rs")));
        assert_eq!(json(&colored(&a, "k.txt")), json(&fresh(&a, "k.txt")));
        assert_ne!(json(&colored(&a, "k.rs")), json(&colored(&a, "k.txt")));
        let mut moved = a.clone();
        moved.lines[0].new_line = Some(7);
        assert_eq!(json(&colored(&moved, "k.rs")), json(&fresh(&moved, "k.rs")));
    }

    #[test]
    fn a_file_the_diff_shows_nothing_of_is_one_place_to_open() {
        let text = "one\ntwo\nthree\n";
        let whole = gaps_of(&[], Some(text));
        let g = whole[0].as_ref().unwrap();
        assert_eq!(whole.len(), 1, "one place: the file itself");
        assert_eq!((g.n, g.o, g.w), (3, 1, 1), "all of it, from the first line");
        assert!(g.x, "and it can be opened");
        // Without the text there is nothing to open, and nothing is offered.
        assert!(gaps_of(&[], None).is_empty());
        // A file that is in the diff and has no lines either (an empty one
        // that was renamed) has no place to open.
        assert!(gaps_of(&[], Some("")).is_empty());
    }
}
