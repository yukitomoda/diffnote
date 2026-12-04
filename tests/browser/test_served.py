"""`diffnote review`'s page: replies,
resolving, the version check, shutting down."""
import unittest

import json
import urllib.parse

import harness
from harness import BrowserCase, Served, add_settings, entries, git, write, make_calc_review, make_gaps_review, make_indent_review, make_login_review, recorded
import os
import pathlib
import shutil

CUR = ".diffnote-revision.is-current"


class ServedCase(BrowserCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.calc, _ = make_calc_review(cls.root)
        cls.login, _ = make_login_review(cls.root)

    def serve(self, master=None):
        self.review = os.path.join(self.fresh("review"), "r.diffnote")
        shutil.copy(master or self.calc, self.review)
        self.server = Served(self.review, author="検証者")
        self.addCleanup(self.server.stop)
        self.b = self.browser
        self.b.open(self.server.url)
        self.b.js("localStorage.setItem('diffnote-hide-resolved','0'); localStorage.setItem('diffnote-layout','unified')")
        self.b.reload()
        self.b.js("window.__marker='same-page'; window.__table=document.querySelector('.diffnote-diff')")

    def write(self, selector, text):
        """Types into a box the way the page hears it (and lets it settle)."""
        self.b.js("var t=document.querySelector(%r); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,%r); t.dispatchEvent(new Event('input',{bubbles:true}))" % (selector, text))
        self.b.settle()

    def paste(self, selector, name, mime, content, base64=False):
        """Pastes a file into a box, as a screenshot from the clipboard arrives."""
        self.b.js("""(function(sel, name, mime, content, base64){
          var bytes = base64 ? Uint8Array.from(atob(content), function (c) { return c.charCodeAt(0); }) : new TextEncoder().encode(content);
          var dt = new DataTransfer(); dt.items.add(new File([bytes], name, {type: mime}));
          var ta = document.querySelector(sel); ta.focus();
          ta.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
        })(%s, %s, %s, %s, %s)""" % (json.dumps(selector), json.dumps(name), json.dumps(mime), json.dumps(content), "true" if base64 else "false"))

    def reply_to(self, card, text, shows=None):
        b = self.b
        b.js(f"var t=document.getElementById({card!r}).querySelector('textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,{text!r}); t.dispatchEvent(new Event('input',{{bubbles:true}}))")
        b.settle()
        b.js(f"document.getElementById({card!r}).querySelector('form.diffnote-reply').requestSubmit()")
        self.assertTrue(b.wait(f"document.getElementById({card!r}).textContent.includes({(shows or text)!r}) && !document.querySelector('.is-pending')"))

    def same_page(self):
        return self.b.js("window.__marker==='same-page' && window.__table===document.querySelector('.diffnote-diff')")

    def card(self, text):
        return self.b.js("""(function(){var c=Array.from(document.querySelectorAll('%s .diffnote-thread')).find(function(t){return t.textContent.includes(%r)}); return c.id})()""" % (CUR, text))

    def counts(self):
        # From the thread list at the side: "open / all" in its badge, and the
        # threads it marks as resolved.
        return self.b.js("""(() => {
            const all = document.querySelector('.diffnote-threadlist').closest('details').querySelector('.diffnote-badge').textContent.split('/')[1].trim();
            const done = document.querySelectorAll('.diffnote-threadlist li.is-resolved').length;
            return `スレッド ${all} 件(解決済み ${done} 件)`;
        })()""")

    def user_config_file(self):
        return os.path.join(harness.USER_CONFIG_DIR, "config.json")

    def settings_section(self):
        return self.b.js("(function(){var p=document.querySelector('[data-diffnote-screen]'); return p && p.dataset.diffnoteScreenSection})()")

    def set_author_via_user_settings(self, name):
        """Opens the settings screen from the sidebar chip (which goes straight
        to its ユーザー設定 section), sets the author name and saves, then goes
        back to the review."""
        b = self.b
        b.click("[data-diffnote-user-settings]")
        self.assertTrue(b.wait("(function(){var p=document.querySelector('[data-diffnote-screen]'); return p && p.dataset.diffnoteScreenSection === 'user'})()"))
        b.set_value("[data-diffnote-user-setting-author]", name)
        b.click("[data-diffnote-user-settings-save]")
        self.assertTrue(b.wait_exists("[data-diffnote-user-settings-saved]"))
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))


class ForwardedHost(ServedCase):
    """The page served under a path of another host's, as an editor in the
    browser forwards a port (code-server's `/proxy/<port>/`): it works when
    the server is told of that host (`--allow-host`), and not otherwise."""

    def forward(self, *extra):
        self.review = os.path.join(self.fresh("review"), "r.diffnote")
        shutil.copy(self.calc, self.review)
        self.server = Served(self.review, author="検証者", extra=extra)
        self.addCleanup(self.server.stop)
        proxy = harness.Forwarded(self.server)
        self.addCleanup(proxy.stop)
        self.b = self.browser
        return proxy

    def test_a_page_under_a_path_of_its_own_works_once_its_host_is_allowed(self):
        proxy = self.forward("--allow-host", harness.Forwarded.HOST)
        b = self.b
        b.open(proxy.url)
        port = urllib.parse.urlsplit(self.server.url).port
        self.assertEqual(b.js("location.pathname"), f"/proxy/{port}/", "the token taken, the page stays under the path")
        # The page asks the server from where it is, and may change the review.
        self.reply_to(self.card("mul の型を確認してください。"), "転送先から")
        self.assertIn("転送先から", recorded(self.review))

    def test_a_host_it_was_not_told_of_is_refused(self):
        proxy = self.forward()
        b = self.b
        b.open(proxy.url, ready="!!document.body && document.body.textContent.includes('--allow-host')")
        self.assertFalse(b.exists(".diffnote-diff"))


class Replies(ServedCase):
    def test_a_reply_shows_at_once_and_is_kept(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        b.js(f"var c=document.getElementById({card!r}); var t=c.querySelector('textarea'); var set=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set; set.call(t,'返信のテスト'); t.dispatchEvent(new Event('input',{{bubbles:true}}))")
        b.js(f"document.getElementById({card!r}).querySelector('form.diffnote-reply').requestSubmit()")
        self.assertTrue(b.wait(f"document.getElementById({card!r}).textContent.includes('返信のテスト') && !document.querySelector('.is-pending')"))
        self.assertTrue(self.same_page())
        authors = b.js(f"Array.from(document.getElementById({card!r}).querySelectorAll('.diffnote-comment__author')).map(function(a){{return a.textContent}})")
        self.assertTrue(authors[-1].startswith("検証者"), authors)
        self.assertEqual(b.js(f"document.getElementById({card!r}).querySelector('textarea').value"), "")
        self.assertIn("返信のテスト", recorded(self.review))

    def test_resolving_and_reopening_change_the_card_and_the_counts(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.assertEqual(self.counts(), "スレッド 4 件(解決済み 1 件)")
        written = entries(self.review)
        b.js(f"document.getElementById({card!r}).querySelector('[data-diffnote-action]').click()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('[data-diffnote-action=reopen]')"))
        self.assertEqual(self.counts(), "スレッド 4 件(解決済み 2 件)")
        self.assertTrue(self.same_page())
        self.assertTrue(harness.until(lambda: entries(self.review) != written))
        b.js(f"document.getElementById({card!r}).querySelector('[data-diffnote-action]').click()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('[data-diffnote-action=resolve]')"))
        self.assertEqual(self.counts(), "スレッド 4 件(解決済み 1 件)")
        self.assertIn("再開 ", recorded(self.review))

    def test_pressing_resolve_twice_quickly_ends_as_the_last_press_says(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        written = entries(self.review)
        # The second press as soon as the page shows the first, before the answer.
        b.js(f"document.getElementById({card!r}).querySelector('[data-diffnote-action]').click()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('[data-diffnote-action=reopen]')"))
        b.js(f"document.getElementById({card!r}).querySelector('[data-diffnote-action]').click()")
        self.assertTrue(harness.until(lambda: entries(self.review) >= written + 2))
        b.settle()
        self.assertEqual(self.counts(), "スレッド 4 件(解決済み 1 件)", "resolved then reopened: as it was")
        self.assertTrue(b.js(f"!!document.getElementById({card!r}).querySelector('[data-diffnote-action=resolve]')"))

    def test_a_failed_change_says_so_and_keeps_the_draft(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        b.js(f"var t=document.getElementById({card!r}).querySelector('textarea'); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,'止まった後'); t.dispatchEvent(new Event('input',{{bubbles:true}}))")
        self.server.shut_down(b)
        b.js(f"document.getElementById({card!r}).querySelector('form.diffnote-reply').requestSubmit()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('.diffnote-error')"))
        self.assertEqual(b.js(f"document.getElementById({card!r}).querySelector('.diffnote-error').textContent"), "サーバーに接続できませんでした")
        self.assertEqual(b.js(f"document.getElementById({card!r}).querySelector('textarea').value"), "止まった後")

    def outside_change(self, card):
        """A change the page doesn't know of (as from another tab)."""
        thread = self.b.js(f"document.getElementById({card!r}).dataset.diffnoteThreadId")
        self.b.js("Diffnote.api.post('/api/threads/%s/replies',{body:'別のタブから'})" % thread)

    def test_coming_back_to_the_window_shows_what_changed_meanwhile(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.outside_change(card)
        self.assertFalse(b.js(f"document.getElementById({card!r}).textContent.includes('別のタブから')"))
        b.js("window.dispatchEvent(new Event('focus'))")
        self.assertTrue(b.wait(f"document.getElementById({card!r}).textContent.includes('別のタブから')"))
        self.assertTrue(self.same_page())

    def test_a_change_made_over_a_stale_page_brings_the_rest_along(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.outside_change(card)
        b.js("var ids=Array.from(document.querySelectorAll('%s .diffnote-thread')).map(function(t){return t.id}); window.__other=ids.find(function(i){return i!==%r})" % (CUR, card))
        b.js("var c=document.getElementById(window.__other); c.querySelector('[data-diffnote-action]').click()")
        self.assertTrue(b.wait(f"document.getElementById({card!r}).textContent.includes('別のタブから')"))

    def test_what_a_comment_says_is_text_and_markdown_never_html_or_script(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        body = '<img src=x onerror="window.__ran=1"> **強調** [悪い](javascript:window.__ran=2) [良い](https://example.com/a) `code`'
        self.reply_to(card, body, shows="良い")
        mine = "[data-diffnote-mine] .diffnote-comment__body"
        self.assertEqual(b.count(f"{mine} img, {mine} script"), 0, "no element from raw HTML")
        self.assertIn('<img src=x onerror="window.__ran=1">', b.text(mine), "it is shown as the text it is")
        self.assertEqual(b.count(f"{mine} strong"), 1)
        self.assertEqual(b.count(f"{mine} code"), 1)
        self.assertEqual(b.count(f"{mine} a"), 1, "only the safe link is a link")
        self.assertEqual(b.js(f"document.querySelector('{mine} a').getAttribute('href')"), "https://example.com/a")
        self.assertIn("悪い", b.text(mine))
        b.settle()
        self.assertFalse(b.js("'__ran' in window"))

    def test_every_comment_has_a_menu_and_only_those_of_the_signed_in_name_are_marked_as_mine(self):
        self.serve()
        b = self.b
        total = b.count("[data-diffnote-comment]")
        self.assertEqual(b.count("[data-diffnote-comment-menu]"), total, "the older ones too")
        self.assertEqual(b.count("[data-diffnote-mine]"), 0, "nothing of 検証者 yet")
        card = self.card("mul の型")
        self.reply_to(card, "あとから書いた返信")
        self.assertEqual(b.count("[data-diffnote-mine]"), 1)
        self.assertIn("あとから書いた返信", b.text("[data-diffnote-mine]"))
        # The menu is shut until it is opened.
        panel = "[data-diffnote-mine] .diffnote-comment__panel"
        self.assertTrue(b.js(f"document.querySelector({json.dumps(panel)}).hidden"))
        b.click("[data-diffnote-mine] [data-diffnote-comment-menu]")
        self.assertFalse(b.js(f"document.querySelector({json.dumps(panel)}).hidden"))

    def test_a_comment_of_another_name_is_asked_about_before_it_is_edited_or_deleted(self):
        self.serve()
        b = self.b
        others = "[data-diffnote-comment]:not([data-diffnote-mine])"
        card = self.card("mul の型")
        first = f"#{card} {others}"
        self.assertTrue(b.exists(first))
        # Edit: a warning first, and nothing changes if it is declined.
        b.click(f"{first} [data-diffnote-edit]")
        self.assertTrue(b.wait_exists(f"{first} [data-diffnote-warn]"))
        warning = b.text(f"{first} [data-diffnote-warn]")
        self.assertIn("reviewer", warning)
        self.assertIn("検証者", warning)
        self.assertFalse(b.exists("[data-diffnote-edit-form]"))
        b.click(f"{first} [data-diffnote-warn-cancel]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(first + ' [data-diffnote-warn]')})"))
        # Agreed: it can be edited, whoever wrote it and whenever.
        b.click(f"{first} [data-diffnote-edit]")
        self.assertTrue(b.wait_exists(f"{first} [data-diffnote-warn]"))
        b.click(f"{first} [data-diffnote-warn-ok]")
        self.assertTrue(b.wait_exists("[data-diffnote-edit-form] textarea"))
        self.write("[data-diffnote-edit-form] textarea", "型は number を想定します。")
        b.js("document.querySelector('[data-diffnote-edit-form]').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-edit-form]')"))
        out = recorded(self.review)
        self.assertIn("型は number を想定します。", out)
        self.assertNotIn("mul の型を確認してください。", out)

    def test_deleting_the_first_comment_of_a_thread_deletes_only_that_comment(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.reply_to(card, "自分の返信")
        b.click(f"#{card} [data-diffnote-comment]:not([data-diffnote-mine]) [data-diffnote-delete]")
        self.assertTrue(b.wait_exists(f"#{card} [data-diffnote-warn]"))
        warning = b.text(f"#{card} [data-diffnote-warn]")
        self.assertIn("reviewer", warning, "whose it is")
        self.assertIn("このコメントだけが削除されます", warning)
        self.assertIn("返信 1 件は残り", warning)
        self.assertIn("mul の型", recorded(self.review), "nothing is deleted before it is agreed")
        b.click(f"#{card} [data-diffnote-warn-ok]")
        self.assertTrue(b.wait(f"!!document.querySelector('#{card} [data-diffnote-deleted]')"))
        self.assertEqual(b.text(f"#{card} [data-diffnote-deleted]"), "このコメントは削除されました")
        out = recorded(self.review)
        self.assertNotIn("mul の型を確認してください。", out)
        self.assertIn("自分の返信", out, "the reply stays")
        self.assertTrue(b.js(f"!!document.getElementById({card!r})"), "so does the thread")
        # What was deleted has no menu, and the list still tells the thread by its reply.
        self.assertEqual(b.count(f"#{card} [data-diffnote-deleted] ~ [data-diffnote-comment-menu]"), 0)
        self.assertTrue(b.js("[...document.querySelectorAll('.diffnote-threadlist__preview')].some(e => e.textContent.includes('自分の返信'))"))
        # Deleting the reply too takes the whole thread with it.
        b.click(f"#{card} [data-diffnote-mine] [data-diffnote-delete]")
        b.click(f"#{card} [data-diffnote-warn-ok]")
        self.assertTrue(b.wait(f"!document.getElementById({card!r})"))

    def test_what_this_session_added_or_edited_is_tinted_faintly(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.assertEqual(b.count("[data-diffnote-changed]"), 0, "nothing of this session yet")
        self.reply_to(card, "追加した")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-changed]').length === 1"))
        # It stays after the page is loaded again.
        b.reload(ready="document.querySelectorAll('[data-diffnote-changed]').length === 1")
        self.assertNotEqual(b.js("getComputedStyle(document.querySelector('[data-diffnote-changed]')).backgroundColor"), "rgba(0, 0, 0, 0)")

    def test_a_comment_of_this_session_can_be_edited(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.reply_to(card, "書き間違えた")
        b.click("[data-diffnote-mine] [data-diffnote-edit]")
        self.assertTrue(b.wait_exists("[data-diffnote-edit-form] textarea"))
        self.assertEqual(b.value("[data-diffnote-edit-form] textarea"), "書き間違えた", "the text as written")
        self.write("[data-diffnote-edit-form] textarea", "書き直した")
        b.js("document.querySelector('[data-diffnote-edit-form]').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-edit-form]') && document.body.textContent.includes('書き直した')"))
        self.assertFalse(b.js("document.body.textContent.includes('書き間違えた')"))
        self.assertTrue(self.same_page())
        out = recorded(self.review)
        self.assertIn("書き直した", out)
        self.assertNotIn("書き間違えた", out)
        # Cancelling leaves it alone.
        b.click("[data-diffnote-mine] [data-diffnote-edit]")
        self.assertTrue(b.wait_exists("[data-diffnote-edit-form]"))
        self.write("[data-diffnote-edit-form] textarea", "やっぱりやめた")
        b.js("Array.from(document.querySelectorAll('[data-diffnote-edit-form] button')).find(function(x){return x.textContent==='キャンセル'}).click()")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-edit-form]')"))
        self.assertIn("書き直した", recorded(self.review))

    def test_a_reply_of_this_session_can_be_deleted_after_confirming(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.reply_to(card, "消したい返信")
        mine = "[data-diffnote-mine]"
        b.click(f"{mine} [data-diffnote-delete]")
        self.assertTrue(b.wait_exists(f"{mine} [data-diffnote-warn]"), "asked first")
        b.click(f"{mine} [data-diffnote-warn-cancel]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(mine + ' [data-diffnote-warn]')})"))
        self.assertIn("消したい返信", recorded(self.review), "declined: still there")
        b.click(f"{mine} [data-diffnote-delete]")
        self.assertTrue(b.wait_exists(f"{mine} [data-diffnote-warn-ok]"))
        b.click(f"{mine} [data-diffnote-warn-ok]")
        self.assertTrue(b.wait("!document.body.textContent.includes('消したい返信')"))
        self.assertNotIn("消したい返信", recorded(self.review))
        self.assertEqual(b.count("[data-diffnote-mine]"), 0)
        self.assertTrue(b.js(f"!!document.getElementById({card!r})"), "the thread stays")

    def test_a_new_thread_can_be_taken_out_again_with_what_it_was_given(self):
        self.serve()
        b = self.b
        b.click(f"{CUR} [data-diffnote-add=global]")
        self.write(".diffnote-compose textarea", "やっぱり要らない全体コメント")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("document.body.textContent.includes('やっぱり要らない全体コメント') && !document.querySelector('.diffnote-compose-wrap')"))
        threads = self.counts()
        b.click("[data-diffnote-global] [data-diffnote-mine] [data-diffnote-delete]")
        self.assertTrue(b.wait_exists("[data-diffnote-global] [data-diffnote-warn-ok]"))
        b.click("[data-diffnote-global] [data-diffnote-warn-ok]")
        self.assertTrue(b.wait("!document.body.textContent.includes('やっぱり要らない全体コメント')"))
        self.assertNotEqual(self.counts(), threads)
        self.assertNotIn("やっぱり要らない全体コメント", recorded(self.review))

    def test_two_servers_at_once_keep_working_in_the_same_browser(self):
        self.serve()
        first = self.server
        other_review = os.path.join(self.fresh("review"), "other.diffnote")
        shutil.copy(self.calc, other_review)
        second = Served(other_review, author="二つ目")
        self.addCleanup(second.stop)
        b = self.b
        # Visiting the second server would, with one shared cookie, log the first out.
        b.open(second.url)
        b.open(first.url.split("/?")[0] + "/")
        self.assertTrue(b.exists(".diffnote-diff"), "the first server still answers")
        b.open(second.url.split("/?")[0] + "/")
        self.assertTrue(b.exists(".diffnote-diff"), "and so does the second")
        # A reply to the first is still accepted.
        card = self.card("mul の型")
        b.open(first.url.split("/?")[0] + "/")
        card = self.card("mul の型")
        self.reply_to(card, "二つのサーバーの間で")
        self.assertIn("二つのサーバーの間で", recorded(self.review))

    def test_the_screen_is_a_page_of_the_review_laid_out_as_the_review_is(self):
        self.serve()
        b = self.b
        # Where the diff's own column starts, before leaving the review.
        diff_left = b.js("document.querySelector('%s section.diffnote-file').getBoundingClientRect().left" % CUR)
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        got = b.js("""(() => {
          const nav = document.querySelector('.diffnote-screen-nav');
          const pane = document.querySelector('.diffnote-screen__pane');
          return { pane: pane.getBoundingClientRect().left,
                   width: pane.getBoundingClientRect().width,
                   sticky: getComputedStyle(nav).position,
                   groups: nav.querySelectorAll('ul').length,
                   order: [...nav.querySelectorAll('[data-diffnote-screen-nav]')]
                     .map(b => b.dataset.diffnoteScreenNav) };
        })()""")
        self.assertAlmostEqual(got["pane"], diff_left, delta=1,
                               msg="the same column as the review, so nothing moves")
        self.assertGreater(got["width"], 500, "and room to put a list in")
        self.assertEqual(got["sticky"], "sticky", "the nav stays while a long pane scrolls")
        self.assertEqual(got["groups"], 2, "what the review holds, then what is set")
        self.assertEqual(got["order"], ["general", "timeline", "attachments", "settings", "user"],
                         "the pane it opens on first, then the rest of the review, then what is set")

    def open_settings(self):
        """Opens the settings screen and switches to its 設定 section (the
        screen itself starts on 全般; see test_the_title_is_the_way_into..."""
        b = self.b
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        b.click("[data-diffnote-screen-nav='settings']")
        self.assertTrue(b.wait_exists("[data-diffnote-setting-title]"))

    def close_settings(self):
        b = self.b
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))

    def save_settings(self):
        b = self.b
        b.click("[data-diffnote-settings-save]")
        self.assertTrue(b.wait_exists("[data-diffnote-settings-saved]"))

    def test_the_title_is_the_way_into_the_settings_screen_and_they_are_kept_in_the_review(self):
        self.serve()
        b = self.b
        self.assertIn("diffnote レビュー", b.text("[data-diffnote-screen-open]"))
        self.assertFalse(b.exists("[data-diffnote-inline=title]"), "the old pencil is gone")
        # The title opens the screen, starting on 全般 (bundle info, actions).
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        # A screen of its own: the review is out of the way (and not taken down).
        self.assertTrue(b.js("document.querySelector('.diffnote-review-body').hidden"))
        self.assertEqual(b.js("document.querySelector('[data-diffnote-screen-open]').getAttribute('aria-pressed')"), "true")
        self.assertEqual(self.settings_section(), "general")
        info = b.text("[data-diffnote-bundle-info]")
        self.assertIn("リビジョン2 件", info)
        self.assertIn("画像0 件", info)
        # 設定 has the form.
        b.click("[data-diffnote-screen-nav='settings']")
        self.assertTrue(b.wait_exists("[data-diffnote-setting-title]"))
        self.assertEqual(self.settings_section(), "settings")
        self.assertEqual(b.value("[data-diffnote-setting-title]"), "")
        self.assertEqual(b.value("[data-diffnote-setting-limit]"), "5")
        self.assertFalse(b.js("document.querySelector('[data-diffnote-setting-ignore]').checked"))
        # Nothing to save until something is changed; and nothing is kept if it is left.
        self.assertTrue(b.js("document.querySelector('[data-diffnote-settings-save]').disabled"))
        b.set_value("[data-diffnote-setting-title]", "新しいタイトル")
        self.assertTrue(b.wait_exists("[data-diffnote-settings-dirty]"), "it says so")
        self.close_settings()
        self.assertFalse(b.js("document.querySelector('.diffnote-review-body').hidden"))
        self.assertNotIn("新しいタイトル", recorded(self.review))
        self.assertIn("diffnote レビュー", b.text("[data-diffnote-screen-open]"))
        # Saved: the screen stays, and says so.
        self.open_settings()
        self.assertEqual(b.value("[data-diffnote-setting-title]"), "", "starts again from what is kept")
        b.set_value("[data-diffnote-setting-title]", "新しいタイトル")
        b.js("document.querySelector('[data-diffnote-setting-ignore]').click()")
        b.set_value("[data-diffnote-setting-limit]", "2")
        self.save_settings()
        self.assertIn("新しいタイトル", b.text("[data-diffnote-screen-open]"))
        self.assertTrue(self.same_page())
        out = recorded(self.review)
        self.assertIn("設定 title=新しいタイトル", out)
        self.assertIn("設定 ignore_whitespace=True", out)
        self.assertIn(f"設定 attachment_limit={2 * 1024 * 1024}", out)
        self.assertTrue(b.js("document.querySelector('[data-diffnote-settings-save]').disabled"), "nothing more to save")
        # Back at the review: what it was told to start from does not change the page it is on.
        self.close_settings()
        self.assertFalse(b.js("document.querySelector('[data-diffnote-ignore-space]').checked"))
        # Esc leaves the screen too, and the limit is what was saved.
        self.open_settings()
        self.assertEqual(b.value("[data-diffnote-setting-limit]"), "2")
        b.settle()  # (the screen listens for Escape once it has been drawn)
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"), "Escape leaves it")
        # Emptied: the default heading comes back.
        self.open_settings()
        b.set_value("[data-diffnote-setting-title]", "")
        self.save_settings()
        self.assertIn("diffnote レビュー", b.text("[data-diffnote-screen-open]"))
        self.assertNotIn("タイトル=", recorded(self.review))

    def test_what_was_being_written_is_still_there_after_a_visit_to_the_settings(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, "書きかけの返信")
        self.open_settings()
        self.assertFalse(b.js("document.querySelector('[data-diffnote-screen]') === null"))
        self.close_settings()
        self.assertEqual(b.value(box), "書きかけの返信")
        self.assertTrue(self.same_page(), "the review was not built again")
        # A tab leaves the settings for the review too.
        self.open_settings()
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))

    def test_a_setting_that_is_not_a_number_or_out_of_range_is_told_and_nothing_is_kept(self):
        self.serve()
        b = self.b
        self.open_settings()
        b.set_value("[data-diffnote-setting-limit]", "")
        b.click("[data-diffnote-settings-save]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen] .diffnote-error"))
        self.assertIn("数字", b.text("[data-diffnote-screen] .diffnote-error"))
        b.set_value("[data-diffnote-setting-limit]", "500")
        b.click("[data-diffnote-settings-save]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-screen] .diffnote-error').textContent.includes('指定してください')"))
        self.assertTrue(b.exists("[data-diffnote-screen]"), "stays to be put right")
        self.assertNotIn("上限", recorded(self.review))

    def test_a_file_over_the_limit_that_was_set_is_refused_on_the_page(self):
        self.serve()
        b = self.b
        self.open_settings()
        b.set_value("[data-diffnote-setting-limit]", "1")
        self.save_settings()
        self.close_settings()
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        b.js("""(function(sel){
          var dt = new DataTransfer(); dt.items.add(new File([new Uint8Array(1200 * 1024)], 'over.bin', {type: 'application/octet-stream'}));
          var ta = document.querySelector(sel); ta.focus();
          ta.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
        })(%s)""" % json.dumps(box))
        self.assertTrue(b.wait("!!document.querySelector('.is-failed[data-diffnote-attach-status]')"))
        self.assertIn("1 MB", b.text("[data-diffnote-attach-status]"))

    def test_the_whole_chip_is_the_button_the_picture_of_the_name_included(self):
        self.serve()
        b = self.b
        got = b.js("""(() => {
          const button = document.querySelector('[data-diffnote-user-settings]');
          const avatar = document.querySelector('.diffnote-user__avatar');
          const r = button.getBoundingClientRect(), a = avatar.getBoundingClientRect();
          const middle = document.elementFromPoint((a.left + a.right) / 2, (a.top + a.bottom) / 2);
          return { inside: button.contains(avatar),
                   covered: a.left >= r.left - 1 && a.right <= r.right + 1 && a.top >= r.top - 1 && a.bottom <= r.bottom + 1,
                   pressed: middle.closest('[data-diffnote-user-settings]') !== null };
        })()""")
        self.assertEqual(got, {"inside": True, "covered": True, "pressed": True}, got)
        # And pressing it there opens the screen, as pressing the name does.
        b.click(".diffnote-user__avatar")
        self.assertTrue(b.wait_exists("[data-diffnote-user-setting-author]"))
        self.assertEqual(self.settings_section(), "user")

    def test_the_user_chip_opens_a_screen_that_sets_the_author_for_every_review(self):
        self.serve()
        b = self.b
        self.addCleanup(lambda: os.path.exists(self.user_config_file()) and os.remove(self.user_config_file()))
        self.assertEqual(b.text("[data-diffnote-author]"), "検証者", "what serve() started it with")
        # Nothing configured yet: the field starts empty. The chip goes straight
        # to ユーザー設定 (not 全般, where the title button lands).
        b.click("[data-diffnote-user-settings]")
        self.assertTrue(b.wait_exists("[data-diffnote-user-setting-author]"))
        self.assertEqual(self.settings_section(), "user")
        self.assertEqual(b.value("[data-diffnote-user-setting-author]"), "")
        self.assertTrue(b.wait("document.activeElement === document.querySelector('[data-diffnote-user-setting-author]')"), "focused")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-user-settings-save]').disabled"), "nothing changed yet")
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))
        self.set_author_via_user_settings("別の人")
        self.assertEqual(b.text("[data-diffnote-author]"), "別の人", "used for the rest of this session too")
        card = self.card("mul の型")
        self.reply_to(card, "名前を変えたあとの返信")
        authors = b.js(f"Array.from(document.getElementById({card!r}).querySelectorAll('.diffnote-comment__author')).map(function(a){{return a.textContent}})")
        self.assertTrue(authors[-1].startswith("別の人"), authors)
        # Kept on this machine: a new server, with nothing else set, starts with it.
        self.server.stop()
        self.server = harness.Served(self.review, author=None)
        self.addCleanup(self.server.stop)
        b.open(self.server.url, ready="!!document.querySelector('.diffnote-file')")
        self.assertEqual(b.text("[data-diffnote-author]"), "別の人")

    def test_too_long_an_author_name_is_refused_and_a_blank_one_clears_it(self):
        self.serve()
        b = self.b
        self.addCleanup(lambda: os.path.exists(self.user_config_file()) and os.remove(self.user_config_file()))
        self.set_author_via_user_settings("別の人")
        b.click("[data-diffnote-user-settings]")
        self.assertTrue(b.wait_exists("[data-diffnote-user-setting-author]"))
        b.set_value("[data-diffnote-user-setting-author]", "あ" * 101)
        b.click("[data-diffnote-user-settings-save]")
        self.assertTrue(b.wait("!!document.querySelector('[data-diffnote-screen] .diffnote-error')"))
        # A blank name clears the configured one (falls back to git's, or the login name --
        # whichever it is here, it is not "別の人" any more, and `config get` says so too).
        b.set_value("[data-diffnote-user-setting-author]", "   ")
        b.click("[data-diffnote-user-settings-save]")
        self.assertTrue(b.wait_exists("[data-diffnote-user-settings-saved]"))
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-author]').textContent!=='別の人'"))
        got = harness.diffnote("config", "get", "author").stdout
        self.assertIn("設定されていません", got, got)

    def test_quitting_without_saving_puts_the_review_back_as_it_was_when_the_server_started(self):
        self.serve()
        b = self.b
        before = recorded(self.review)
        card = self.card("mul の型")
        self.reply_to(card, "捨てる返信")
        self.assertIn("捨てる返信", recorded(self.review))
        self.assertFalse(b.exists("[data-diffnote-discard]"), "the way out is behind the arrow")
        b.click("[data-diffnote-quit-more]")
        self.assertTrue(b.wait_exists("[data-diffnote-discard]"))
        b.click("[data-diffnote-discard]")
        self.assertTrue(b.wait_exists("[data-diffnote-discard-confirm]"), "asked again")
        self.assertTrue(b.js("""(function (m) { var r = m.getBoundingClientRect();
          return r.right <= innerWidth && [...m.children].every(function (c) { return c.scrollWidth <= m.clientWidth; }); })(
          document.querySelector('.diffnote-quit__menu'))"""), "what it says fits in the menu, and the menu in the window")
        self.assertIn("捨てる返信", recorded(self.review), "nothing is thrown away before it is confirmed")
        b.click("[data-diffnote-discard-confirm]")
        self.assertTrue(b.wait("!document.getElementById('app')"))
        told = b.js("document.body.textContent")
        self.assertIn("保存せずに終了しました", told)
        self.assertIn("破棄しました", told)
        self.assertEqual(recorded(self.review), before)
        self.assertTrue(any("保存せずに終了" in l for l in self.wait_said()), "the terminal says so too")

    def wait_said(self):
        harness.until(lambda: any("保存せずに終了" in l for l in self.server.said_more()), timeout=5)
        return self.server.said_more()

    def test_many_revisions_do_not_change_the_top_bar(self):
        self.serve()
        b = self.b
        before = b.js("document.querySelector('.diffnote-topbar').offsetHeight")
        # Many tabs, as a long review has.
        b.js("""(function(){var ul=document.querySelector('.diffnote-revisions ul'); var li=ul.querySelector('li');
          for (var i=0;i<12;i++) { var c=li.cloneNode(true); c.querySelector('a').textContent='#'+(i+3)+' abcdef'+i+' (2026-09-21)'; ul.appendChild(c); } })()""")
        b.settle()
        self.assertEqual(b.js("document.querySelector('.diffnote-topbar').offsetHeight"), before, "the bar keeps its height")
        nav = b.js("(() => { const n = document.querySelector('.diffnote-revisions'); return {over: n.scrollWidth > n.clientWidth, bar: n.offsetHeight - n.clientHeight}; })()")
        self.assertTrue(nav["over"], "the tabs scroll sideways")
        self.assertEqual(nav["bar"], 0, "with no scroll bar taking height")
        for sel in ("[data-diffnote-shutdown]",):
            h = b.js(f"document.querySelector({json.dumps(sel)}).getBoundingClientRect().height")
            self.assertLess(h, 32, f"{sel} stays on one line")
        right = b.js("document.querySelector('[data-diffnote-quit-more]').getBoundingClientRect().right")
        self.assertLessEqual(right, b.js("innerWidth"), "and is in the window")
        # The wheel scrolls them sideways.
        b.js("document.querySelector('.diffnote-revisions').scrollLeft = 0")
        b.js("document.querySelector('.diffnote-revisions').dispatchEvent(new WheelEvent('wheel', {deltaY: 120, bubbles: true, cancelable: true}))")
        self.assertGreater(b.js("document.querySelector('.diffnote-revisions').scrollLeft"), 0)

    def test_the_author_is_at_the_foot_of_the_side_like_a_signed_in_user(self):
        self.serve()
        b = self.b
        pos = b.js("(() => { const u = document.querySelector('[data-diffnote-user]').getBoundingClientRect(); const s = document.querySelector('.diffnote-sidebar').getBoundingClientRect(); return {gap: s.bottom - u.bottom, inside: u.left >= s.left && u.right <= s.right}; })()")
        self.assertLess(pos["gap"], 12, "at the foot of the side")
        self.assertTrue(pos["inside"])
        self.assertEqual(b.text("[data-diffnote-user] [data-diffnote-author]"), "検証者")
        self.assertEqual(b.text(".diffnote-user__avatar"), "検")
        # Pressing it opens the settings screen, at ユーザー設定 (like the title
        # opens it at 全般).
        b.click("[data-diffnote-user-settings]")
        self.assertTrue(b.wait_exists("[data-diffnote-user-setting-author]"))
        b.settle()  # the screen's own Escape listener is attached by an effect
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))

    def test_each_blank_line_in_a_comment_is_kept(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, "上\n\n\n\n下")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        body = f"#{card} .diffnote-comment__body"
        self.assertTrue(b.wait(f"!document.querySelector('.is-pending') && [...document.querySelectorAll({json.dumps(body)})].some(e => e.textContent.includes('下'))"))
        # Three blank lines: the paragraph break, and two more, each one line high.
        self.assertEqual(b.js(f"[...document.querySelectorAll({json.dumps(body)})].find(e => e.textContent.includes('下')).querySelectorAll('.diffnote-blank').length"), 2)
        heights = b.js(f"(() => {{ const e = [...document.querySelectorAll({json.dumps(body)})].find(e => e.textContent.includes('下')); const p = e.querySelectorAll('p'); return [p[1].getBoundingClientRect().top - p[0].getBoundingClientRect().bottom, p[0].getBoundingClientRect().height]; }})()")
        self.assertGreater(heights[0], 2 * heights[1] * 0.9, "the gap is about two lines of text more than a single break")

    def test_the_shutdown_button_stops_the_server_and_says_roughly_what_was_saved(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.reply_to(card, "終了前の返信")
        b.js(f"document.getElementById({card!r}).querySelector('[data-diffnote-action]').click()")
        self.assertTrue(harness.until(lambda: "解決" in recorded(self.review)))
        b.js("document.querySelector('[data-diffnote-shutdown]').click()")
        # (The page's own scripts are in its body, so look for the page going.)
        self.assertTrue(b.wait("!document.getElementById('app')"))
        told = b.js("document.body.textContent")
        self.assertIn("終了しました", told)
        self.assertIn("返信 1 件を追加", told)
        self.assertIn("解決 1 件", told)
        self.assertIn("保存先", told)
        self.assertIn("スレッド 4 件", told)
        self.assertIn(os.path.basename(self.review), told)


LOGIN = "table[data-diffnote-file='src/auth/login.ts']"


class StartsAtTheLatest(ServedCase):
    def test_the_page_is_never_drawn_at_another_revision_first(self):
        # What the page draws first, seen as it is drawn (a script that runs
        # before the page's own): never the first revision, for a moment,
        # before the one it opens at.
        b = self.browser
        added = b.cdp.call("Page.addScriptToEvaluateOnNewDocument", source="""
          window.__firstRevision = null;
          new MutationObserver(function (_, o) {
            var r = document.querySelector('.diffnote-revision');
            if (r) { window.__firstRevision = r.id; o.disconnect(); }
          }).observe(document, {childList: true, subtree: true});""")["result"]["identifier"]
        self.addCleanup(lambda: b.cdp.call("Page.removeScriptToEvaluateOnNewDocument", identifier=added))
        self.serve()
        self.assertEqual(b.js("window.__firstRevision"), "rev-1")


class Search(ServedCase):
    """The search in the left pane (Ctrl+Shift+F): the files' names, the diff's
    lines (folded files too) and the comments, each gone to from the list,
    or one after another with Enter."""

    def ctrl_f(self):
        """Ctrl+Shift+F where the keys are: whether the page took it."""
        return self.b.js("""(function () {
          var e = new KeyboardEvent('keydown', {key: 'f', ctrlKey: true, shiftKey: true, bubbles: true, cancelable: true});
          (document.activeElement || document.body).dispatchEvent(e);
          return e.defaultPrevented; })()""")

    def search(self, text):
        """Types `text` into the box and waits for what it finds (typing is
        searched for once it stops)."""
        b = self.b
        b.set_value("[data-diffnote-search-input]", text)
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search]').dataset.diffnoteSearchAsked === %s" % json.dumps(text)))
        b.settle()

    def count(self):
        return self.b.text("[data-diffnote-search-count]")

    def now_marked(self):
        """How many places the page marks as the one gone to."""
        return self.b.js("CSS.highlights.get('diffnote-search-now') ? CSS.highlights.get('diffnote-search-now').size : 0")

    def test_past_the_most_it_says_so_and_can_be_asked_for_all_which_are_drawn_a_part_at_a_time(self):
        repo = os.path.join(self.root, "many")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        lines = lambda first: first + "\n" + "".join(f"row {n}\n" for n in range(2, 3001))
        write(repo, "many.txt", lines("first"))
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "c1")
        write(repo, "many.txt", lines("FIRST"))
        git(repo, "commit", "-q", "-am", "c2")
        review = os.path.join(self.root, "many.diffnote")
        harness.review_of(repo, review, "HEAD", base="HEAD~1", comments=[{"file": "many.txt", "line": "FIRST", "body": "x"}])
        self.serve(review)
        b = self.b
        self.ctrl_f()
        self.search("row")
        self.assertEqual(self.count(), "1000+ 件")
        self.assertEqual(b.count("[data-diffnote-search-hit]"), 1000)
        b.click("[data-diffnote-search-all]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '2999 件'", timeout=30), self.count())
        self.assertFalse(b.exists("[data-diffnote-search-capped]"))
        # Drawn a thousand at a time, more as the list's end is reached.
        self.assertEqual(b.count("[data-diffnote-search-hit]"), 1000)
        b.js("document.querySelector('[data-diffnote-search-more]').scrollIntoView()")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-search-hit]').length === 2000"))
        # Going to one not drawn yet draws it (Shift+Enter: the last).
        b.js("document.querySelector('[data-diffnote-search-input]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', shiftKey: true, bubbles: true}))")
        self.assertTrue(b.wait("!!document.querySelector('[data-diffnote-search-hit=\"2998\"]')"))
        # Another text is searched for with the most again.
        self.search("ro")
        self.assertEqual(self.count(), "1000+ 件")
        self.assertTrue(b.exists("[data-diffnote-search-all]"))

    def test_a_file_the_review_does_not_show_is_searched_and_opened_to_what_was_found(self):
        # The repository has more than the diff: a long file it doesn't touch
        # (stored with the rest of the tree, so the review has it of itself).
        repo = os.path.join(self.root, "search-others")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        write(repo, "a.txt", "one\n")
        write(repo, "notes/other.txt", "".join("needle here\n" if n == 900 else f"line {n}\n" for n in range(1, 1201)))
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "c1")
        write(repo, "a.txt", "ONE\n")
        git(repo, "commit", "-q", "-am", "c2")
        master = os.path.join(self.root, "search-others.diffnote")
        harness.review_of(repo, master, "HEAD", base="HEAD~1", extra=["--snapshot", "full"],
                          comments=[{"file": "a.txt", "line": "ONE", "body": "x"}])
        self.serve(master)
        b = self.b
        self.ctrl_f()
        self.search("needle")
        self.assertEqual(self.count(), "1 件")
        self.assertTrue(b.exists("[data-diffnote-search-others]"))
        # The diff's files only: not that one.
        b.click("[data-diffnote-search-diff-only]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '一致なし'"), self.count())
        b.click("[data-diffnote-search-diff-only]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '1 件'"), self.count())
        b.click("[data-diffnote-search-file='notes/other.txt'] [data-diffnote-search-hit]")
        row = f"{CUR} section.diffnote-file[data-diffnote-file='notes/other.txt'] [data-diffnote-new='900']"
        self.assertTrue(b.wait_exists(row), "opened, as far as the line")
        self.assertTrue(b.wait("decodeURIComponent(location.hash).includes('at=lines:notes/other.txt:R900')"))
        self.assertTrue(b.wait("CSS.highlights.get('diffnote-search-now') && CSS.highlights.get('diffnote-search-now').size === 1"))
        # Its name too.
        self.search("other.txt")
        self.assertTrue(b.wait("!!document.querySelector(\"[data-diffnote-search-file='notes/other.txt'] .diffnote-search__name\")"))
        # A file the review's settings leave out isn't searched, unless the
        # search is told not to keep to them. (Not one opened: that one the
        # page shows. Anew, then.)
        self.server.api("/api/settings", {"ignore": "notes/\n"})
        b.reload()
        self.ctrl_f()
        self.search("needle")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-ignore]').getAttribute('aria-pressed') === 'true'"))
        self.assertEqual(self.count(), "一致なし")
        b.click("[data-diffnote-search-ignore]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '1 件'"), self.count())
        b.click("[data-diffnote-search-ignore]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '一致なし'"), self.count())

    def test_a_file_of_the_diff_the_settings_leave_out_is_searched_when_told_to(self):
        repo = os.path.join(self.root, "search-left-out")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        write(repo, "a.txt", "one\n")
        write(repo, "gen/out.txt", "made\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "c1")
        write(repo, "a.txt", "ONE\n")
        write(repo, "gen/out.txt", "made again\n")
        git(repo, "commit", "-q", "-am", "c2")
        master = os.path.join(self.root, "search-left-out.diffnote")
        harness.review_of(repo, master, "HEAD", base="HEAD~1", extra=["--snapshot", "full"],
                          comments=[{"file": "a.txt", "line": "ONE", "body": "x"}])
        self.serve(master)
        b = self.b
        self.server.api("/api/settings", {"ignore": "gen/\n"})
        b.reload()
        self.assertTrue(b.wait_exists("[data-diffnote-ignored]"), "left out of the page")
        self.ctrl_f()
        self.search("made again")
        self.assertEqual(self.count(), "一致なし")
        b.click("[data-diffnote-search-ignore]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '1 件' && !!document.querySelector('[data-diffnote-search-others]')"), self.count())
        b.click("[data-diffnote-search-file='gen/out.txt'] [data-diffnote-search-hit]")
        self.assertTrue(b.wait_exists(f"{CUR} section.diffnote-file[data-diffnote-file='gen/out.txt'] [data-diffnote-new='1']"), "opened as a file")

    def test_the_lines_the_diff_leaves_out_are_found_and_shown_when_gone_to(self):
        master, _ = harness.make_gaps_review(self.root, name="search-gaps")
        self.serve(master)
        b = self.b
        self.ctrl_f()
        self.search("row 50")
        self.assertEqual(self.count(), "1 件", "a line the diff leaves out")
        row50 = f"{CUR} table[data-diffnote-file='long.txt'] [data-diffnote-new='50']"
        self.assertFalse(b.exists(row50), "left out, so not drawn")
        b.click("[data-diffnote-search-file='long.txt'] [data-diffnote-search-hit]")
        self.assertTrue(b.wait_exists(row50), "shown")
        self.assertTrue(b.wait("decodeURIComponent(location.hash).includes('at=lines:long.txt:R50')"))
        self.assertTrue(b.wait("CSS.highlights.get('diffnote-search-now') && CSS.highlights.get('diffnote-search-now').size === 1"))
        # A line the diff has is found where the diff has it, not again:
        # `twenty` removed and `TWENTY` added, and no third.
        self.search("TWENTY")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '2 件'"), self.count())

    def test_ctrl_f_opens_it_and_what_is_found_is_listed_and_gone_to(self):
        self.serve()
        b = self.b
        self.assertFalse(b.exists("[data-diffnote-search]"), "the files and threads, at first")
        self.assertTrue(self.ctrl_f(), "the page's own search")
        self.assertTrue(b.wait("document.activeElement && document.activeElement.matches('[data-diffnote-search-input]')"))
        self.assertFalse(self.ctrl_f(), "again from its box: the browser's")
        # A name and a line of calc.py.
        self.search("calc")
        self.assertEqual(self.count(), "2 件")
        self.assertEqual(b.js("[...document.querySelectorAll('[data-diffnote-search-file]')].map(g => g.dataset.diffnoteSearchFile)"), ["calc.py"])
        # Enter goes to each in turn, the page marking the one gone to.
        b.js("document.querySelector('[data-diffnote-search-input]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '1 / 2'"))
        b.js("document.querySelector('[data-diffnote-search-input]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '2 / 2'"))
        self.assertTrue(b.wait("CSS.highlights.get('diffnote-search-now') && CSS.highlights.get('diffnote-search-now').size === 1"))
        self.assertTrue(b.wait("CSS.highlights.get('diffnote-search').size >= 2"), "every one in view is marked")
        # Each is in the address, and the browser's back returns from it.
        line = b.js("decodeURIComponent(location.hash)")
        self.assertRegex(line, r"at=lines:calc\.py:[LR]?\d+(-\d+)?$")
        b.js("document.querySelector('[data-diffnote-search-input]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', shiftKey: true, bubbles: true}))")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '1 / 2'"), "and back")
        self.assertTrue(b.wait("decodeURIComponent(location.hash).includes('at=file:calc.py')"), b.js("location.hash"))
        b.js("history.back()")
        self.assertTrue(b.wait("decodeURIComponent(location.hash) === %s" % json.dumps(line)))
        # The comments too, after the files; pressing one goes to its thread.
        self.search("mul")
        self.assertTrue(b.exists("[data-diffnote-search-comments]"))
        hit = b.js("document.querySelector('[data-diffnote-search-comments] [data-diffnote-search-hit]').dataset.diffnoteSearchHit")
        b.click(f"[data-diffnote-search-hit='{hit}']")
        self.assertTrue(b.wait(f"document.querySelector('[data-diffnote-search-count]').textContent.startsWith('{int(hit) + 1} / ')"))
        self.assertTrue(b.wait("CSS.highlights.get('diffnote-search-now').size === 1"), "in the comment")
        # Upper and lower case told apart when asked.
        self.search("MUL")
        self.assertNotEqual(self.count(), "一致なし")
        b.click("[data-diffnote-search-case]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-search-count]').textContent === '一致なし'"))
        # Escape: back to the files and threads.
        b.js("document.querySelector('[data-diffnote-search-input]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-search]') && !!document.querySelector('.diffnote-filelist')"))

    def test_a_folded_file_and_one_looked_at_are_searched_and_opened_to_what_was_found(self):
        self.serve(tree_review(self.root, "search-folded"))
        b = self.b
        d = f"{CUR} section.diffnote-file[data-diffnote-file='a/b/c/d']"
        self.assertFalse(b.js(f"document.querySelector({json.dumps(d + ' details')}).open"), "a file with no thread starts folded")
        # Looked at, g is not in the page at all.
        g = f"{CUR} section.diffnote-file[data-diffnote-file='a/b/e/f/g']"
        b.click(f"{g} [data-diffnote-viewed]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(g)})"))
        self.ctrl_f()
        self.search("two")
        self.assertEqual(self.count(), "3 件", "every file's line, folded or looked at")
        b.click("[data-diffnote-search-file='a/b/c/d'] [data-diffnote-search-hit]")
        self.assertTrue(b.wait(f"document.querySelector({json.dumps(d + ' details')}).open"), "opened")
        self.assertTrue(b.wait("CSS.highlights.get('diffnote-search-now') && CSS.highlights.get('diffnote-search-now').size === 1"))
        b.click("[data-diffnote-search-file='a/b/e/f/g'] [data-diffnote-search-hit]")
        self.assertTrue(b.wait_exists(g), "brought back")
        self.assertTrue(b.wait("CSS.highlights.get('diffnote-search-now').size === 1"))


class NewRelease(ServedCase):
    """A newer release of diffnote is marked, quietly, at the link to it (what
    GitHub said is kept by the browser for a day: put there, here, so that
    nothing is asked of it)."""

    def open_with(self, tag, update_check=True):
        review = os.path.join(self.fresh("release"), "r.diffnote")
        shutil.copy(self.calc, review)
        server = Served(review, author="t", update_check=update_check)
        self.addCleanup(server.stop)
        b = self.b = self.browser
        # (The page's own origin, but not the page, to keep it before it looks.)
        b.open(server.url.split("/?")[0] + "/nothing-here", ready="document.readyState === 'complete'")
        b.js("localStorage.setItem('diffnote-latest-release', JSON.stringify({at: Date.now(), tag: %s}))" % json.dumps(tag))
        b.open(server.url)
        return b

    def test_a_newer_release_is_marked_at_the_link_and_the_link_goes_to_it(self):
        b = self.open_with("v99.0.0")
        mark = "[data-diffnote-new-release='v99.0.0']"
        self.assertTrue(b.wait_exists(mark))
        self.assertTrue(b.js(f"document.querySelector({json.dumps(mark)}).closest('a').href.endsWith('/releases/latest')"))
        self.assertIn("v99.0.0", b.js(f"document.querySelector({json.dumps(mark)}).closest('a').title"))

    def test_the_same_or_an_older_one_is_not(self):
        b = self.open_with("v0.0.1")
        self.assertTrue(b.wait_exists(".diffnote-sidebar__github"))
        b.settle()
        self.assertFalse(b.exists("[data-diffnote-new-release]"))

    def test_nothing_is_looked_at_when_asked_not_to(self):
        b = self.open_with("v99.0.0", update_check=False)
        self.assertTrue(b.wait_exists(".diffnote-sidebar__github"))
        b.settle()
        self.assertFalse(b.exists("[data-diffnote-new-release]"))


class ViewKeptAcrossRuns(ServedCase):
    """How the page is shown is kept in the user settings, so a later run --
    on another port, which the browser keeps apart -- starts the same."""

    def test_what_is_chosen_on_the_page_is_how_the_next_run_starts(self):
        self.serve()
        b = self.b
        b.click("[data-diffnote-view-menu]")
        # (Side by side is where a wide window starts: unified shows the choice.)
        b.click("[data-diffnote-layout=unified]")
        b.click("[data-diffnote-wrap]")
        self.assertTrue(b.wait("document.body.classList.contains('diffnote-nowrap')"))
        harness.until(lambda: harness.user_view() == {"layout": "unified", "wrap": False})
        self.assertEqual(harness.user_view(), {"layout": "unified", "wrap": False})
        port = self.server.url.split(":")[2].split("/")[0]
        self.server.stop()
        # (author=None: the user settings are left as the page left them.)
        again = Served(self.review, author=None, keep_view=True)
        self.addCleanup(again.stop)
        self.assertNotEqual(again.url.split(":")[2].split("/")[0], port, "another address, so nothing the browser kept")
        b.open(again.url, ready="!!document.querySelector('.diffnote-file')")
        self.assertTrue(b.wait_exists("table.diffnote-diff"))
        self.assertFalse(b.exists("table.diffnote-diff--split"), "unified, as chosen")
        self.assertTrue(b.js("document.body.classList.contains('diffnote-nowrap')"), "and not wrapped")


class SidebarWidth(ServedCase):
    """The left pane's right edge is dragged to make it wider or narrower,
    and the width is kept with the user settings."""

    WIDTH = "Math.round(document.querySelector('.diffnote-revision.is-current .diffnote-sidebar').getBoundingClientRect().width)"

    def width(self):
        return self.b.js(self.WIDTH)

    def becomes(self, width):
        """Waits for the pane to be `width` wide (the page draws a moment later)."""
        return self.b.wait(f"{self.WIDTH} === {width}")

    def drag_by(self, dx):
        b = self.b
        x, y = b.center("[data-diffnote-sidebar-resize]")
        b.cdp.mouse("mouseMoved", x, y)
        b.cdp.mouse("mousePressed", x, y, 1)
        for i in range(1, 9):
            b.cdp.mouse("mouseMoved", x + dx * i / 8, y, 1)
        b.cdp.mouse("mouseReleased", x + dx, y)

    def kept(self, width):
        return harness.until(lambda: harness.user_view().get("sidebar_width") == width, timeout=5)

    def test_dragging_the_edge_changes_the_width_and_it_is_kept(self):
        self.serve()
        b = self.b
        start = self.width()
        diff = "document.querySelector('.diffnote-revision.is-current .diffnote-viewbar').getBoundingClientRect().left"
        diff0 = b.js(diff)
        self.drag_by(120)
        self.assertTrue(self.becomes(start + 120), self.width())
        self.assertAlmostEqual(b.js(diff), diff0 + 120, delta=2, msg="the diff makes room")
        self.assertTrue(self.kept(start + 120), harness.user_view())
        # Not wider than half the window (or 1000px), however far it is taken.
        half = min(1000, b.js("Math.floor(innerWidth / 2)"))
        self.drag_by(2000)
        self.assertTrue(self.becomes(half), self.width())
        # Nor narrower than its least.
        self.drag_by(-2000)
        self.assertTrue(self.becomes(180), self.width())
        # The keys move it too, and a double click puts it back as it was.
        b.js("document.querySelector('[data-diffnote-sidebar-resize]').focus()")
        b.cdp.key("ArrowRight", "ArrowRight", 39)
        self.assertTrue(self.becomes(196), self.width())
        b.js("document.querySelector('[data-diffnote-sidebar-resize]').dispatchEvent(new MouseEvent('dblclick', {bubbles: true}))")
        self.assertTrue(self.becomes(start), self.width())
        # The settings screens have a column of their own: the review's pane
        # made wider leaves theirs as it is, and is as it was when back.
        self.drag_by(120)
        self.assertTrue(self.becomes(start + 120), self.width())
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        self.assertAlmostEqual(b.js("document.querySelector('.diffnote-screen-nav').getBoundingClientRect().width"), start, delta=2)
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))
        self.assertTrue(self.becomes(start + 120), self.width())


def tree_review(root, name):
    """A review of `a/b/c/d`, `a/b/e/f/g` and `a/b/e/f/h`, each changed, with a
    thread on `h` (so that one file starts open: a page counts as loaded when
    a diff shows)."""
    repo = os.path.join(root, name)
    os.makedirs(repo)
    harness.git(repo, "init", "-q", "-b", "main")
    paths = ["a/b/c/d", "a/b/e/f/g", "a/b/e/f/h"]
    for p in paths:
        harness.write(repo, p, "one\n")
    harness.git(repo, "add", "-A")
    harness.git(repo, "commit", "-q", "-m", "c1")
    harness.git(repo, "tag", "c1")
    for p in paths:
        harness.write(repo, p, "two\n")
    harness.git(repo, "commit", "-q", "-am", "c2")
    harness.git(repo, "tag", "c2")
    master = os.path.join(root, name + ".diffnote")
    harness.review_of(repo, master, "c2", base="c1", comments=[{"file": "a/b/e/f/h", "line": "two", "body": "x"}])
    return master


class IgnoredFiles(ServedCase):
    """The review's own list of files not to show (設定, as a .gitignore)."""

    def left_out(self):
        """The files listed as left out, by path, in order."""
        return self.b.js("[...document.querySelectorAll('%s [data-diffnote-ignored-file]')].map(function (e) { return e.dataset.diffnoteIgnoredFile; })" % CUR)

    def test_files_named_in_the_settings_leave_the_page_and_are_listed_as_left_out(self):
        self.serve(tree_review(self.root, "ignored"))
        b = self.b
        shown = "[...document.querySelectorAll('%s section.diffnote-file')].map(function (s) { return s.dataset.diffnoteFile; })" % CUR
        self.assertEqual(sorted(b.js(shown)), ["a/b/c/d", "a/b/e/f/g", "a/b/e/f/h"])
        b.click("[data-diffnote-screen-open]")
        b.click("[data-diffnote-screen-nav='settings']")
        self.assertTrue(b.wait_exists("[data-diffnote-setting-ignore-files]"))
        # Not a pattern: said, and nothing changes.
        b.set_value("[data-diffnote-setting-ignore-files]", "[z-a]")
        b.click("[data-diffnote-settings-save]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-screen-pane] .diffnote-error') && document.querySelector('[data-diffnote-screen-pane] .diffnote-error').textContent.includes('1 行目')"))
        # `e/` would take g and h; h has a thread, so it stays.
        b.set_value("[data-diffnote-setting-ignore-files]", "# 見なくてよい\ne/\n")
        b.click("[data-diffnote-settings-save]")
        self.assertTrue(b.wait_exists("[data-diffnote-settings-saved]"))
        self.assertIn("e/", harness.member(self.review, "settings.json"))
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait(f"{shown}.length === 2"))
        self.assertEqual(sorted(b.js(shown)), ["a/b/c/d", "a/b/e/f/h"])
        self.assertFalse(b.exists(f"{CUR} [data-diffnote-file-link='a/b/e/f/g']"), "not in the list either")
        self.assertIn("(1)", b.text(f"{CUR} [data-diffnote-ignored] summary"))
        self.assertEqual(self.left_out(), ["a/b/e/f/g"])

    def test_a_file_is_left_out_from_its_own_menu_unless_it_has_threads(self):
        self.serve(tree_review(self.root, "ignored-menu"))
        b = self.b
        shown = "[...document.querySelectorAll('%s section.diffnote-file')].map(function (s) { return s.dataset.diffnoteFile; })" % CUR
        file = lambda p: f"{CUR} section.diffnote-file[data-diffnote-file='{p}']"
        was_open = b.js(f"document.querySelector({json.dumps(file('a/b/c/d') + ' details')}).open")
        b.click(f"{file('a/b/c/d')} [data-diffnote-file-menu]")
        self.assertTrue(b.wait_exists(f"{file('a/b/c/d')} [data-diffnote-ignore-file]"))
        self.assertEqual(b.js(f"document.querySelector({json.dumps(file('a/b/c/d') + ' details')}).open"), was_open,
                         "the menu doesn't fold or open the file")
        # Over the files after it (their headers are sticky layers too).
        on_top = b.js("""(function (el) { var r = el.getBoundingClientRect();
          return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === el; })(
          document.querySelector(%s))""" % json.dumps(file('a/b/c/d') + " [data-diffnote-ignore-file]"))
        self.assertTrue(on_top, "the menu is what is under the pointer")
        b.click(f"{file('a/b/c/d')} [data-diffnote-ignore-file]")
        self.assertTrue(b.wait(f"{shown}.length === 2"))
        self.assertIn("/a/b/c/d", harness.member(self.review, "settings.json"))
        self.assertEqual(self.left_out(), ["a/b/c/d"])
        # A file with a thread would be shown all the same: the item says so.
        b.click(f"{file('a/b/e/f/h')} [data-diffnote-file-menu]")
        self.assertTrue(b.js(f"document.querySelector({json.dumps(file('a/b/e/f/h') + ' [data-diffnote-ignore-file]')}).disabled"))
        # And a second file goes on the end of the list, the first kept.
        b.escape()
        b.click(f"{file('a/b/e/f/g')} [data-diffnote-file-menu]")
        b.click(f"{file('a/b/e/f/g')} [data-diffnote-ignore-file]")
        self.assertTrue(b.wait(f"{shown}.length === 1"))
        # Listed as a tree, like the files above: `a/b/` holding `c/d` and `e/f/g`.
        self.assertEqual(self.left_out(), ["a/b/c/d", "a/b/e/f/g"])
        labels = b.js("[...document.querySelectorAll('%s [data-diffnote-ignored] .diffnote-filelist__dirname, %s [data-diffnote-ignored-file]')].map(function (e) { return e.textContent; })" % (CUR, CUR))
        self.assertEqual(labels, ["a/b/", "c/d", "e/f/g"])
        self.assertIn("/a/b/c/d", harness.member(self.review, "settings.json"))
        self.assertIn("/a/b/e/f/g", harness.member(self.review, "settings.json"))


def project_of_repos(root, name):
    """A project directory with two repositories under it, `backend/repo-a`
    (`a.txt` changed) and `mobile-app` (`m.txt` and `n.txt` changed), each
    on a `feature` branch one commit past `main`."""
    project = os.path.join(root, name)
    for d, files in (("backend/repo-a", ["a.txt"]), ("mobile-app", ["m.txt", "n.txt"])):
        repo = os.path.join(project, d)
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        for f in files:
            harness.write(repo, f, "one\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1 " + d)
        harness.git(repo, "checkout", "-q", "-b", "feature")
        for f in files:
            harness.write(repo, f, "one\ntwo\n")
        # (mobile-app's work is the later, so the timeline's order is known.)
        when = "2026-09-21T10:00:00+09:00" if d == "mobile-app" else "2026-09-20T10:00:00+09:00"
        harness.git(repo, "commit", "-q", "-am", "c2 " + d, "--date", when)
    return project


class Workspace(ServedCase):
    """A review of several repositories under one directory: the page shows
    their files under their directories, the base of each, and each one's
    commits apart."""

    def test_the_page_shows_the_repositories_files_bases_and_commits_apart(self):
        project = project_of_repos(self.root, "ws")
        self.review = os.path.join(project, "ws.diffnote")
        self.server = Served(self.review, cwd=project, author="検証者", extra=["--type", "workspace"])
        self.addCleanup(self.server.stop)
        b = self.b = self.browser
        b.open(self.server.url, ready="!!document.querySelector('.diffnote-file')")
        # (Unified: the rows the test names are the unified table's.)
        b.js("localStorage.setItem('diffnote-layout','unified')")
        b.reload(ready="!!document.querySelector('.diffnote-file')")
        files = b.js("[...document.querySelectorAll('%s section.diffnote-file')].map(function (s) { return s.dataset.diffnoteFile; })" % CUR)
        self.assertEqual(files, ["backend/repo-a/a.txt", "mobile-app/m.txt", "mobile-app/n.txt"])
        # The file list is a group per repository, its files named from the
        # repository's directory (which is never joined to them), with what
        # it is compared from and up to.
        groups = b.js("""[...document.querySelectorAll('%s [data-diffnote-repo-group]')].map(function (g) {
          return [g.dataset.diffnoteRepoGroup, [...g.querySelectorAll('.diffnote-filelist__file a')].map(function (a) { return a.textContent; })];
        })""" % CUR)
        self.assertEqual(groups, [["backend/repo-a", ["a.txt"]], ["mobile-app", ["m.txt", "n.txt"]]])
        self.assertRegex(b.text(f"{CUR} [data-diffnote-repo-group='mobile-app'] [data-diffnote-repo-range]"), r"^HEAD [0-9a-f]{7}→[0-9a-f]{7}$")
        # Each repository has a color of its own, and its files are drawn in it.
        color = lambda sel, prop: b.js("getComputedStyle(document.querySelector(%s)).%s" % (json.dumps(sel), prop))
        a_band = color(f"{CUR} section[data-diffnote-file='backend/repo-a/a.txt']", "borderLeftColor")
        m_band = color(f"{CUR} section[data-diffnote-file='mobile-app/m.txt']", "borderLeftColor")
        self.assertNotEqual(a_band, m_band)
        self.assertEqual(m_band, color(f"{CUR} [data-diffnote-repo-group='mobile-app']", "borderLeftColor"))
        self.assertEqual(m_band, color(f"{CUR} section[data-diffnote-file='mobile-app/n.txt']", "borderLeftColor"))
        # The top lists them; one is gone to from there.
        b.click("[data-diffnote-repos-button]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-repos-panel]').hidden"))
        self.assertEqual(b.js("[...document.querySelectorAll('[data-diffnote-repo-jump]')].map(function (e) { return e.dataset.diffnoteRepoJump; })"), ["backend/repo-a", "mobile-app"])
        self.assertIn("2 ファイル", b.text("[data-diffnote-repo-jump='mobile-app']"))
        b.click(f"{CUR} [data-diffnote-repo-group='mobile-app'] summary")  # (folded, to be opened by the jump)
        self.assertTrue(b.wait(f"!document.querySelector(\"{CUR} [data-diffnote-repo-group='mobile-app'] details\").open"))
        b.click("[data-diffnote-repo-jump='mobile-app']")
        self.assertTrue(b.wait(f"document.querySelector(\"{CUR} [data-diffnote-repo-group='mobile-app'] details\").open"))
        self.assertTrue(b.js("document.querySelector('[data-diffnote-repos-panel]').hidden"), "and the list goes")
        # The base names how many, and says each one's commit when asked.
        self.assertIn("2 リポジトリ", b.text("[data-diffnote-base]"))
        self.assertIn("backend/repo-a:", b.js("document.querySelector('[data-diffnote-base] code').title"))
        # A comment on a line of one of them is kept under that path.
        # (Files with no thread start folded: opened first.)
        b.click(f"{CUR} [data-diffnote-open-all]")
        self.assertTrue(b.wait_exists(f"{CUR} table[data-diffnote-file='mobile-app/m.txt'] tr[data-diffnote-new='2']"))
        b.choose(f"{CUR} table[data-diffnote-file='mobile-app/m.txt'] tr[data-diffnote-new='2'] .diffnote-line__gutter-new")
        self.assertTrue(b.wait_exists(".diffnote-compose"))
        self.write(".diffnote-compose textarea", "モバイル側")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-compose-wrap')"))
        self.assertIn("mobile-app/m.txt:2", recorded(self.review))
        # The thread list says whose it is, in the same color.
        self.assertTrue(b.wait_exists(f"{CUR} .diffnote-threadlist li[data-diffnote-thread-repo='mobile-app']"))
        # The timeline lists the revision's commits by repository.
        b.click("[data-diffnote-screen-open]")
        b.click("[data-diffnote-screen-nav='timeline']")
        self.assertTrue(b.wait_exists("[data-diffnote-timeline-pane]"))
        groups = b.js("[...document.querySelectorAll('[data-diffnote-commit-repo]')].map(function (g) { return [g.dataset.diffnoteCommitRepo, g.querySelectorAll('[data-diffnote-commit]').length]; })")
        # (Newest first, so the repository whose commit came last leads.)
        self.assertEqual(groups, [["mobile-app", 1], ["backend/repo-a", 1]])


class ViewedLeavesTheNextFileInPlace(ServedCase):
    """A file marked as looked at leaves the page: if it was being read (its
    top scrolled away, its end not), the page goes to where it began, which
    is where the next file then starts."""

    def long_review(self):
        repo = os.path.join(self.root, "long-%s" % self._testMethodName)
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        names = ["a.txt", "b.txt", "c.txt"]
        for n in names:
            harness.write(repo, n, "".join("%s %d\n" % (n, i) for i in range(120)))
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1")
        for n in names:
            harness.write(repo, n, "".join("%s %d!\n" % (n, i) for i in range(120)))
        harness.git(repo, "commit", "-q", "-am", "c2")
        master = repo + ".diffnote"
        # (A thread on each, so that each starts open.)
        harness.review_of(repo, master, "HEAD", base="HEAD~1",
                          comments=[{"file": n, "line": "%s 0!" % n, "body": n} for n in names])
        self.serve(master)
        return self.b

    def section(self, name):
        return f"{CUR} section.diffnote-file[data-diffnote-file='{name}']"

    def top(self, name):
        return self.b.js("document.querySelector(%s).getBoundingClientRect().top" % json.dumps(self.section(name)))

    def bars(self, name):
        return self.b.js("parseFloat(getComputedStyle(document.querySelector(%s)).scrollMarginTop)" % json.dumps(self.section(name)))

    def scroll_to(self, y):
        self.b.js("window.scrollTo(0, %d)" % y)
        self.b.settle()

    def test_marked_at_its_end_the_next_file_is_where_the_marked_one_began(self):
        b = self.long_review()
        bars = self.bars("b.txt")
        # Near the end of a.txt: its top far above, its end still in view.
        a_end = b.js("(function(){var r=document.querySelector(%s).getBoundingClientRect(); return r.bottom + window.scrollY})()" % json.dumps(self.section("a.txt")))
        self.scroll_to(a_end - 300)
        self.assertLess(self.top("a.txt"), bars)
        b.click(f"{self.section('a.txt')} [data-diffnote-viewed]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(self.section('a.txt'))})"))
        self.assertTrue(b.wait(f"Math.abs(document.querySelector({json.dumps(self.section('b.txt'))}).getBoundingClientRect().top - {bars}) < 2"),
                        "b.txt starts under the bars: %s" % self.top("b.txt"))

    def test_a_file_whose_top_is_in_view_moves_nothing(self):
        b = self.long_review()
        self.scroll_to(0)
        b.click(f"{self.section('a.txt')} [data-diffnote-viewed]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(self.section('a.txt'))})"))
        b.settle()
        self.assertEqual(b.js("window.scrollY"), 0)

    def test_a_file_above_what_is_read_leaves_the_reading_where_it_was(self):
        b = self.long_review()
        # Reading b.txt, part way down; a.txt is wholly above.
        b_top = b.js("document.querySelector(%s).getBoundingClientRect().top + window.scrollY" % json.dumps(self.section("b.txt")))
        self.scroll_to(b_top + 400)
        line = f"{self.section('b.txt')} tr[data-diffnote-new='40']"
        before = b.js("document.querySelector(%s).getBoundingClientRect().top" % json.dumps(line))
        b.click(f"{CUR} [data-diffnote-check='a.txt']")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(self.section('a.txt'))})"))
        b.settle()
        after = b.js("document.querySelector(%s).getBoundingClientRect().top" % json.dumps(line))
        self.assertLess(abs(after - before), 2, "the line read stays put")


class FoldAll(ServedCase):
    """Every file of the revision opened, or folded, at once."""

    def test_the_buttons_open_and_fold_every_file_and_draw_what_they_open(self):
        self.serve(tree_review(self.root, "fold"))
        b = self.b
        opened = "[...document.querySelectorAll('%s section.diffnote-file > details')].map(function (d) { return d.open; })" % CUR
        self.assertEqual(sorted(b.js(opened)), [False, False, True], "as they start: the one with a thread open")
        b.click(f"{CUR} [data-diffnote-open-all]")
        self.assertTrue(b.wait(f"{opened}.every(function (o) {{ return o; }})"))
        self.assertTrue(b.wait("document.querySelectorAll('%s section.diffnote-file table.diffnote-diff').length === 3" % CUR),
                        "a file opened this way is drawn")
        b.click(f"{CUR} [data-diffnote-fold-all]")
        self.assertTrue(b.wait(f"{opened}.every(function (o) {{ return !o; }})"))
        # Pressed again, it does it again (after one was opened by hand).
        b.click(f"{CUR} section.diffnote-file[data-diffnote-file='a/b/c/d'] summary")
        self.assertTrue(b.wait(f"{opened}.some(function (o) {{ return o; }})"))
        b.click(f"{CUR} [data-diffnote-fold-all]")
        self.assertTrue(b.wait(f"{opened}.every(function (o) {{ return !o; }})"))


class FileTree(ServedCase):
    """The files beside the diff, as a tree of their directories."""

    def test_directories_that_hold_one_thing_are_joined_and_the_check_is_at_the_right(self):
        self.serve(tree_review(self.root, "tree"))
        b = self.b
        shape = b.js("""(function walk(ul) {
          return [...ul.children].map(function (li) {
            var dir = li.querySelector(':scope > .diffnote-filelist__dirname');
            return dir ? [dir.textContent, walk(li.querySelector(':scope > ul'))]
                       : li.querySelector('a').textContent + '=' + li.querySelector('a').dataset.diffnoteFileLink;
          });
        })(document.querySelector('%s .diffnote-filelist > ul'))""" % CUR)
        self.assertEqual(shape, [["a/b/", ["c/d=a/b/c/d", ["e/f/", ["g=a/b/e/f/g", "h=a/b/e/f/h"]]]]])
        # The check is the last thing on a file's row, at its right end.
        last = b.js("document.querySelector('%s .diffnote-filelist [data-diffnote-file-link=\"a/b/e/f/g\"]').parentElement.lastElementChild.dataset.diffnoteCheck" % CUR)
        self.assertEqual(last, "a/b/e/f/g")
        # Before it is checked, the tick is there to see (faintly), in the list
        # and on the file's own 確認済み button alike.
        for where in (f"{CUR} [data-diffnote-check='a/b/e/f/g']", f"{CUR} [data-diffnote-viewed='a/b/e/f/h']"):
            tick = "document.querySelector(%s)" % json.dumps(where + " .diffnote-tick svg")
            self.assertTrue(b.js("!!" + tick), where)
            self.assertNotEqual(b.js("getComputedStyle(%s).visibility" % tick), "hidden")
        b.click("[data-diffnote-check='a/b/e/f/g']")
        self.assertTrue(b.wait("!!document.querySelector('[data-diffnote-check=\"a/b/e/f/g\"][aria-pressed=\"true\"] .diffnote-tick.is-on')"))
        # A file is still reached by its row.
        b.click(f"{CUR} [data-diffnote-file-link='a/b/c/d']")
        self.assertTrue(b.wait("location.hash.includes('file')"))

    def ignore(self, under, item):
        """Right-clicks `under` in the file list, and takes what the menu
        offers: the review's list of files not to show, as it then is."""
        b = self.b
        b.right_click(f"{CUR} .diffnote-filelist {under}")
        menu = "[data-diffnote-tree-menu] [data-diffnote-tree-ignore]"
        self.assertTrue(b.wait_exists(menu))
        self.assertEqual(b.js("document.querySelector(%s).textContent" % json.dumps(menu)), item)
        before = harness.member(self.review, "settings.json")
        b.click(menu)
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-tree-menu]')"))
        harness.until(lambda: harness.member(self.review, "settings.json") != before)
        return json.loads(harness.member(self.review, "settings.json"))["ignore"]

    def test_a_right_click_copies_the_path_or_the_name_of_a_directory_or_a_file(self):
        self.serve(tree_review(self.root, "tree-copy"))
        b = self.b
        # (What the page puts on the clipboard, kept to look at.)
        b.js("window.__copied = []; navigator.clipboard.writeText = function (t) { window.__copied.push(t); return Promise.resolve(); }")
        def copy(under, which):
            b.right_click(f"{CUR} .diffnote-filelist {under}")
            item = f"[data-diffnote-tree-menu] [data-diffnote-tree-copy='{which}']"
            self.assertTrue(b.wait_exists(item))
            b.click(item)
            self.assertTrue(b.wait("!document.querySelector('[data-diffnote-tree-menu]')"), "the menu goes once copied")
        # `e/` of the row `e/f/`: the directory by itself, without its `/`.
        copy("[data-diffnote-tree-dir='a/b/e/']", "path")
        copy("[data-diffnote-tree-dir='a/b/e/']", "name")
        copy("[data-diffnote-tree-file='a/b/c/d']", "path")
        copy("[data-diffnote-tree-file='a/b/c/d']", "name")
        self.assertEqual(b.js("window.__copied"), ["a/b/e", "e", "a/b/c/d", "d"])
        b.right_click(f"{CUR} .diffnote-filelist [data-diffnote-tree-file='a/b/c/d']")
        self.assertTrue(b.wait_exists("[data-diffnote-tree-menu]"))
        self.assertEqual(b.js("[...document.querySelectorAll('[data-diffnote-tree-menu] button')].map(e => e.textContent)"),
                         ["相対パスをコピー", "名前をコピー", "このファイルを無視"])

    def test_each_directory_of_a_joined_row_and_each_file_can_be_left_out_by_a_right_click(self):
        self.serve(tree_review(self.root, "tree-ignore"))
        b = self.b
        # `e/f/` is one row: `e/` is the directory `a/b/e/` by itself.
        self.assertEqual(
            b.js("[...document.querySelectorAll('%s .diffnote-filelist [data-diffnote-tree-dir]')].map(s => s.textContent + '=' + s.dataset.diffnoteTreeDir)" % CUR),
            ["a/=a/", "b/=a/b/", "c/=a/b/c/", "e/=a/b/e/", "f/=a/b/e/f/"])
        self.assertEqual(self.ignore("[data-diffnote-tree-dir='a/b/e/']", "このディレクトリを無視"), "/a/b/e/")
        # g goes; h stays for its thread.
        self.assertTrue(b.wait_exists(f"{CUR} [data-diffnote-ignored-file='a/b/e/f/g']"))
        self.assertTrue(b.exists(f"{CUR} [data-diffnote-file-link='a/b/e/f/h']"))
        # The file name of a row: the file. (The `c/` before it is a directory.)
        self.assertEqual(self.ignore("[data-diffnote-tree-file='a/b/c/d']", "このファイルを無視"), "/a/b/e/\n/a/b/c/d")
        # A file with a thread would be shown all the same: not offered.
        b.right_click(f"{CUR} .diffnote-filelist [data-diffnote-tree-file='a/b/e/f/h']")
        self.assertTrue(b.wait_exists("[data-diffnote-tree-menu]"))
        self.assertTrue(b.js("document.querySelector('[data-diffnote-tree-ignore]').disabled"))
        b.settle()  # (the menu listens for Escape once it has been drawn)
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-tree-menu]')"))
        # The top of a joined row is the directory at the top.
        self.assertEqual(self.ignore("[data-diffnote-tree-dir='a/']", "このディレクトリを無視"), "/a/b/e/\n/a/b/c/d\n/a/")


class NewThreadsOnLines(ServedCase):
    def gutter(self, kind, n, table=LOGIN):
        return f"{CUR} {table} tr[data-diffnote-{kind}='{n}'] .diffnote-line__gutter-{kind}"

    def send_box(self, text):
        self.write(".diffnote-composer-row textarea", text)
        self.b.js("document.querySelector('.diffnote-composer-row .diffnote-compose').requestSubmit()")

    def test_pressing_a_line_number_opens_a_box_and_the_thread_is_put_in_place(self):
        self.serve(self.login)
        b = self.b
        before = b.count(f"{CUR} .diffnote-thread")
        b.choose(self.gutter("new", 6))
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:6")
        self.assertTrue(b.wait("document.activeElement.tagName==='TEXTAREA'"))
        self.send_box("1 行へのコメント")
        self.assertTrue(b.wait(f"!document.querySelector('.diffnote-composer-row') && document.querySelectorAll('{CUR} .diffnote-thread').length === {before + 1}"))
        self.assertTrue(self.same_page())
        row = self.gutter("new", 6)
        self.assertTrue(b.js(f"(function(){{var r=document.querySelector({row!r}).closest('tr'); var n=r.nextElementSibling; return r.classList.contains('diffnote-line--commented') && n.classList.contains('diffnote-thread-row') && n.textContent.includes('1 行へのコメント')}})()"))
        self.assertEqual(self.counts(), f"スレッド {before + 1} 件(解決済み 0 件)")
        self.assertTrue(any("login.ts:6" in l for l in recorded(self.review).splitlines() if "新規" in l))

    def test_the_box_for_chosen_lines_has_a_button_that_copies_a_link_to_them(self):
        self.serve(self.login)
        b = self.b
        b.choose_lines(self.gutter("old", 8), self.gutter("new", 12))
        self.assertEqual(b.js("document.querySelector('.diffnote-compose__head .diffnote-copy').getAttribute('data-diffnote-copy')"),
                         "src/auth/login.ts:9-12@1")
        b.escape()
        # Removed lines only: the old side, with L.
        b.choose(self.gutter("old", 8))
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:L8")
        self.assertEqual(b.js("document.querySelector('.diffnote-compose__head .diffnote-copy').getAttribute('data-diffnote-copy')"),
                         "src/auth/login.ts:L8@1")

    def test_dragging_over_removed_and_added_lines_chooses_them_all(self):
        self.serve(self.login)
        b = self.b
        b.drag(self.gutter("old", 8), self.gutter("new", 12))
        self.assertEqual(b.count(".diffnote-select"), 5, "the removed line and four added ones")
        self.assertEqual(b.count(".diffnote-select-first"), 1)
        self.assertEqual(b.count(".diffnote-select-last"), 1)
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:9-12")
        self.send_box("ドラッグで選んだ範囲")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row')"))
        self.assertTrue(any("login.ts:9-12 <- src/auth/login.ts:8" in l for l in recorded(self.review).splitlines()), recorded(self.review))

    def test_shift_click_extends_the_choice_and_a_draft_survives_choosing_again(self):
        self.serve(self.login)
        b = self.b
        b.click_at(self.gutter("new", 2))
        # The page draws the choice before it can be extended: a person cannot
        # press twice inside one frame, and the shift-click reads what is
        # chosen now.
        self.assertTrue(b.wait("document.querySelectorAll('.diffnote-select').length === 1"))
        b.click_at(self.gutter("new", 4), modifiers=8)
        self.assertTrue(b.wait("document.querySelectorAll('.diffnote-select').length === 3"))
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:2-4")
        self.write(".diffnote-composer-row textarea", "書きかけ")
        b.click_at(self.gutter("new", 5))
        self.assertEqual(b.count(".diffnote-composer-row"), 1)
        self.assertEqual(b.value(".diffnote-composer-row textarea"), "書きかけ")
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row') && !document.querySelector('.diffnote-select')"))

    def test_no_thread_is_highlighted_while_lines_are_being_chosen(self):
        self.serve(self.login)
        b = self.b
        b.hover(f"{CUR} .diffnote-thread summary")
        self.assertGreaterEqual(b.count(".diffnote-range"), 1)
        b.press(self.gutter("new", 6))
        self.assertEqual(b.count(".diffnote-range"), 0)
        for n in (5, 4, 3, 2):
            x, y = b.center(self.gutter("new", n))
            b.cdp.mouse("mouseMoved", x, y, 1)
            self.assertEqual(b.count(".diffnote-range"), 0, n)
            self.assertEqual(b.count(".diffnote-thread.diffnote-hover"), 0, n)
        b.release(self.gutter("new", 2))
        self.assertEqual(b.count(".diffnote-select-first"), 1)

    def test_a_failed_send_keeps_the_box_and_the_words(self):
        self.serve(self.login)
        b = self.b
        b.choose(self.gutter("new", 6))
        self.write(".diffnote-composer-row textarea", "止まった後")
        self.server.shut_down(b)
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!!document.querySelector('.diffnote-compose .diffnote-error')"))
        self.assertEqual(b.value(".diffnote-composer-row textarea"), "止まった後")
        self.assertTrue(b.js("document.querySelector('.diffnote-compose').style.display !== 'none'"))

    def test_the_thread_is_followed_into_the_other_revision(self):
        self.serve(self.calc)
        b = self.b
        b.choose(f"{CUR} table[data-diffnote-file='calc.py'] tr[data-diffnote-new='14'] .diffnote-line__gutter-new")
        self.send_box("mul の戻り値を確認")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row')"))
        b.click("[data-diffnote-revision-link='0']")
        where = b.js("""(function(){var t=Array.from(document.querySelectorAll('#rev-0 .diffnote-thread')).find(function(t){return t.textContent.includes('mul の戻り値を確認')}); return t.querySelector('.diffnote-thread__where').textContent})()""")
        self.assertEqual(where, "calc.py:12", "line 14 of the new revision is line 12 of the old one")
        self.assertGreater(b.count("#rev-0 .diffnote-reply"), 0, "still interactive")


class IgnoreWhitespaceDefault(ServedCase):
    """The review says how the page starts; changing it on the page is for that page only."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.indent, _ = make_indent_review(cls.root)

    def test_switching_it_on_the_page_is_not_kept_in_the_review(self):
        self.serve(self.indent)
        b = self.b
        read = lambda: pathlib.Path(self.review).read_bytes()
        before = read()
        self.assertFalse(b.js("document.querySelector('[data-diffnote-ignore-space]').checked"), "the default is to show them")
        b.click("[data-diffnote-ignore-space]")
        self.assertTrue(b.wait("document.querySelectorAll('tr.diffnote-line--removed').length === 1"))
        b.settle()
        self.assertEqual(read(), before, "nothing was written")
        self.assertEqual(b.js("fetch('/api/whitespace', {method: 'POST', headers: {'X-Diffnote': '1'}, body: '{}'}).then(r => r.status)"), 404, "and nothing to ask the server to keep")
        # A page opened again starts as the review says: not ignoring.
        b.reload(ready="!!document.querySelector('.diffnote-file')")
        self.assertFalse(b.js("document.querySelector('[data-diffnote-ignore-space]').checked"))
        self.assertEqual(b.count("tr.diffnote-line--removed"), 3)

    def test_a_review_that_says_to_ignore_it_starts_so_and_the_page_can_still_show_them(self):
        review = os.path.join(self.fresh("review"), "ws.diffnote")
        shutil.copy(self.indent, review)
        add_settings(review, {"ignore_whitespace": True})
        self.review = review
        self.server = Served(review, author="検証者")
        self.addCleanup(self.server.stop)
        b = self.b = self.browser
        b.open(self.server.url, ready="!!document.querySelector('.diffnote-file')")
        b.js("localStorage.setItem('diffnote-layout','unified')")
        b.reload(ready="!!document.querySelector('.diffnote-file')")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-ignore-space]').checked"))
        self.assertEqual(b.count("tr.diffnote-line--removed"), 1)
        b.click("[data-diffnote-ignore-space]")
        self.assertTrue(b.wait("document.querySelectorAll('tr.diffnote-line--removed').length === 3"))
        self.assertIn("設定 ignore_whitespace=True", recorded(review), "the review itself says so")


class CompareWithAnEarlierRevision(ServedCase):
    """The base in the top bar is a menu: a revision can be looked at against an earlier one."""

    def choose(self, value):
        self.b.js("(s => { s.value = %r; s.dispatchEvent(new Event('change', {bubbles: true})); })(document.querySelector('[data-diffnote-base-select]'))" % value)

    def test_the_menu_offers_the_base_and_the_earlier_revisions_and_only_when_there_is_one(self):
        self.serve()
        b = self.b
        options = b.js("[...document.querySelectorAll('[data-diffnote-base-select] option')].map(o => o.textContent)")
        self.assertEqual(len(options), 2, options)
        self.assertRegex(options[0], r"^[0-9a-f]{7}$")
        self.assertTrue(options[1].startswith("#1 "), options)
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-base-select]')"), "nothing is earlier than the first")

    def test_the_revision_is_shown_against_the_chosen_one_and_nothing_is_recorded(self):
        self.serve()
        b = self.b
        self.choose("0")
        self.assertTrue(b.wait_exists("[data-diffnote-compare-note]"))
        self.assertRegex(b.text("[data-diffnote-compare-note]"), r"^#1 [0-9a-f]{7} \.\. #2 [0-9a-f]{7}$")
        self.assertTrue(b.exists("[data-diffnote-compare-note] svg.diffnote-icon"), "marked as something to notice")
        self.assertIn("表示だけの切り替え", b.js("document.querySelector('[data-diffnote-compare-note]').title"), "the explanation is the tooltip")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-base]').classList.contains('is-changed')"))
        # (What the view holds, and that nothing is written, is in tests/cli.rs:
        # here, that the page draws it.)
        self.assertTrue(b.wait(f"document.querySelectorAll('{CUR} tr.diffnote-line--added').length === 3"))
        # The threads are where they are in this view.
        self.card("mul の型")
        self.choose("")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-compare-note]')"))
        self.assertGreater(b.count(f"{CUR} tr.diffnote-line--added"), 3, "the base's diff again")

    def test_a_thread_on_a_line_is_written_against_the_base_whatever_it_is_compared_with(self):
        self.serve()
        b = self.b
        self.choose("0")
        self.assertTrue(b.wait_exists("[data-diffnote-compare-note]"))
        # A removed line is not in this revision: pressing it does nothing.
        b.choose(f"{CUR} tr.diffnote-line--removed .diffnote-line__gutter-old")
        b.settle()
        self.assertFalse(b.exists(".diffnote-composer-row"))
        # The `raise` line (line 9 of this revision) can be commented on.
        row = f"{CUR} tr.diffnote-line--added[data-diffnote-new='9'] .diffnote-line__gutter-new"
        b.choose(row)
        self.assertTrue(b.wait_exists(".diffnote-composer-row"))
        self.assertEqual(b.text(".diffnote-compose__where"), "calc.py:9")
        self.write(".diffnote-composer-row textarea", "比べた画面で書きました")
        b.js("document.querySelector('.diffnote-composer-row .diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row')"))
        self.assertTrue(any("calc.py:9" in l for l in recorded(self.review).splitlines()), recorded(self.review))
        self.assertIn("比べた画面で書きました", recorded(self.review))
        # Back at the base: the thread is on the same line there.
        self.choose("")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-compare-note]')"))
        self.card("比べた画面で書きました")
        self.assertEqual(b.js("[...document.querySelectorAll('%s .diffnote-thread')].find(t => t.textContent.includes('比べた画面で書きました')).querySelector('.diffnote-thread__where').textContent" % CUR), "calc.py:9")

    def test_a_file_that_is_only_shown_for_its_thread_can_be_commented_on_too(self):
        repo = os.path.join(self.root, "onlythread")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        harness.write(repo, "a.txt", "a1\n")
        harness.write(repo, "b.txt", "b1\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1")
        harness.git(repo, "tag", "c1")
        harness.write(repo, "a.txt", "a2\n")
        harness.git(repo, "commit", "-q", "-am", "c2")
        harness.git(repo, "tag", "c2")
        master = os.path.join(self.root, "onlythread.diffnote")
        harness.review_of(repo, master, "c2", base="c1", comments=[
            {"file": "a.txt", "line": "a2", "body": "a への指摘"},
        ])
        harness.write(repo, "b.txt", "b2\n")
        harness.git(repo, "commit", "-q", "-am", "c3")
        harness.git(repo, "tag", "c3")
        harness.review_of(repo, master, "c3", comments=[{"global": True, "body": "二つ目"}])
        self.serve(master)
        b = self.b
        self.choose("0")
        self.assertTrue(b.wait_exists("[data-diffnote-compare-note]"))
        section = f"{CUR} section.diffnote-file[data-diffnote-file='a.txt']"
        self.assertTrue(b.wait_exists(section), "a.txt is only here for its thread")
        self.assertEqual(b.count(f"{section} tr.diffnote-line--added"), 0, "it is not in what changed between the two")
        b.click(f"{section} [data-diffnote-file-menu]")  # (the file's menu, then its item)
        b.click(f"{section} [data-diffnote-add=file]")
        self.write(".diffnote-compose textarea", "a.txt 全体について")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-compose-wrap')"), b.js("[...document.querySelectorAll('.diffnote-error')].map(e=>e.textContent).join('|')"))
        self.assertTrue(any("ファイル全体: a.txt" in l for l in recorded(self.review).splitlines()), recorded(self.review))

    def test_a_file_marked_as_looked_at_stays_so_in_the_other_view(self):
        self.serve()
        b = self.b
        section = f"{CUR} section.diffnote-file[data-diffnote-file='calc.py']"
        b.click(f"{section} [data-diffnote-viewed]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(section)})"))
        self.choose("0")
        self.assertTrue(b.wait_exists("[data-diffnote-compare-note]"))
        self.assertFalse(b.exists(section), "still looked at")

    def test_it_falls_back_to_the_base_when_the_tab_changes_to_the_first_revision(self):
        self.serve()
        b = self.b
        self.choose("0")
        self.assertTrue(b.wait_exists("[data-diffnote-compare-note]"))
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-compare-note]')"))


class ViewedKeptInTheReview(ServedCase):
    """A file marked as looked at is kept in the review, for the revision and
    the name it was marked in: the next run starts with it marked."""

    def test_a_file_looked_at_is_so_in_the_next_run_for_that_name_and_revision(self):
        self.serve()
        b = self.b
        section = f"{CUR} section.diffnote-file[data-diffnote-file='calc.py']"
        b.click(f"{section} [data-diffnote-viewed]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(section)})"))
        harness.until(lambda: "calc.py" in harness.member(self.review, "viewed.json"))
        viewed = json.loads(harness.member(self.review, "viewed.json"))
        self.assertEqual([list(by) for by in viewed.values()], [["検証者"]], "one revision's, of the one who marked it")

        self.server.stop()
        again = Served(self.review, author="検証者")
        self.addCleanup(again.stop)
        b.open(again.url, ready="!!document.querySelector('.diffnote-filelist')")
        self.assertTrue(b.wait_exists(f"{CUR} .diffnote-filelist li.is-viewed"), "still looked at")
        self.assertFalse(b.exists(section))
        # Another revision is another.
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait_exists(section))
        b.click("[data-diffnote-revision-link='1']")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(section)})"))
        # Another name has looked at nothing.
        self.set_author_via_user_settings("別の人")
        self.assertTrue(b.wait_exists(section))
        self.assertFalse(b.exists(f"{CUR} .diffnote-filelist li.is-viewed"))

    def test_a_file_looked_at_stays_so_in_the_revisions_after_while_it_is_the_same(self):
        repo = os.path.join(self.root, "carried")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        harness.write(repo, "a.txt", "a1\n")
        harness.write(repo, "b.txt", "b1\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1")
        harness.git(repo, "tag", "c1")
        harness.write(repo, "a.txt", "a2\n")
        harness.write(repo, "b.txt", "b2\n")
        harness.git(repo, "commit", "-q", "-am", "c2")
        harness.git(repo, "tag", "c2")
        master = os.path.join(self.root, "carried.diffnote")
        # (A thread on each: a file with none starts folded.)
        harness.review_of(repo, master, "c2", base="c1", comments=[
            {"file": "a.txt", "line": "a2", "body": "a への指摘"},
            {"file": "b.txt", "line": "b2", "body": "b への指摘"},
        ])
        # Only b.txt changes again: a.txt is the same file in the second revision.
        harness.write(repo, "b.txt", "b3\n")
        harness.git(repo, "commit", "-q", "-am", "c3")
        harness.git(repo, "tag", "c3")
        harness.review_of(repo, master, "c3")
        self.serve(master)
        b = self.b
        a = f"{CUR} section.diffnote-file[data-diffnote-file='a.txt']"
        bb = f"{CUR} section.diffnote-file[data-diffnote-file='b.txt']"
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait_exists(a))
        b.click(f"{a} [data-diffnote-viewed]")
        b.click(f"{bb} [data-diffnote-viewed]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(a)}) && !document.querySelector({json.dumps(bb)})"))
        b.click("[data-diffnote-revision-link='1']")
        self.assertTrue(b.wait_exists(bb), "b.txt has changed since: to be looked at again")
        self.assertFalse(b.exists(a), "a.txt is the same: still looked at")
        # Taken back in the second revision: there, and not in the first.
        b.click(f"{CUR} [data-diffnote-check='a.txt']")
        self.assertTrue(b.wait_exists(a))
        harness.until(lambda: "null" in harness.member(self.review, "viewed.json"))

        self.server.stop()
        again = Served(self.review, author="検証者")
        self.addCleanup(again.stop)
        b.open(again.url, ready="!!document.querySelector('.diffnote-filelist')")
        self.assertTrue(b.wait_exists(a), "the second revision: taken back")
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(a)}) && !document.querySelector({json.dumps(bb)})"), "the first: as it was")


PNG_1X1 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
SVG_OK = '<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"><rect width="8" height="8" fill="blue"/></svg>'


class Images(ServedCase):
    def test_a_pasted_picture_is_put_in_the_review_and_shown_in_the_comment(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, "見てください")
        self.paste(box, "shot.png", "image/png", PNG_1X1, base64=True)
        self.assertTrue(b.wait("!!document.querySelector('[data-diffnote-attach-status]')"))
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-attach-status]').textContent.includes('画像を追加しました')"))
        self.assertIn("バンドルの大きさ", b.text("[data-diffnote-attach-status]"))
        text = b.js(f"document.querySelector({json.dumps(box)}).value")
        self.assertRegex(text, r"!\[画像\]\(diffnote-image:[0-9a-f]{64}\)")
        self.assertEqual(len([n for n in harness.zip_names(self.review) if n.startswith("images/")]), 1, "one image in the bundle")
        # Sent: the picture is in the comment, drawn as an <img>.
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        img = f"#{card} .diffnote-comment__body img.diffnote-image"
        self.assertTrue(b.wait_exists(img))
        self.assertTrue(b.wait(f"document.querySelector({json.dumps(img)}).naturalWidth === 1"), "it loaded from the server")
        # Kept in the review as it is, and put in an export as it is.
        self.assertIn("diffnote-image:", recorded(self.review))
        exported = b.js("fetch('/export').then(r => r.text())")
        self.assertIn("data:image/png;base64,iVBORw0KGgo", exported)
        # ... and that page, opened from a file, shows it (nothing to ask).
        path = os.path.join(self.fresh("export"), "with-image.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(exported)
        b.open(pathlib.Path(path).as_uri(), ready="!!document.querySelector('.diffnote-comment__body img.diffnote-image')")
        self.assertTrue(b.wait("document.querySelector('.diffnote-comment__body img.diffnote-image').naturalWidth === 1"))

    def test_the_button_is_above_the_box_it_is_for(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        above = lambda box: b.js("(() => { const t = document.querySelector(%s).getBoundingClientRect(); const a = document.querySelector(%s).closest('form').querySelector('[data-diffnote-attach]').closest('label').getBoundingClientRect(); return a.bottom <= t.top + 1; })()" % (json.dumps(box), json.dumps(box)))
        self.assertTrue(above(f"#{card} .diffnote-reply textarea"), "reply")
        b.click(f"{CUR} [data-diffnote-add=global]")
        self.assertTrue(b.wait_exists(".diffnote-compose textarea[placeholder^='コメントを書く']"))
        self.assertTrue(above(".diffnote-compose textarea[placeholder^='コメントを書く']"), "new comment")

    def test_any_file_can_be_attached_and_is_offered_only_to_be_saved(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.paste(box, "notes.txt", "text/plain", "hello attachment")
        self.assertTrue(b.wait("!!document.querySelector('[data-diffnote-attach-status]') && document.querySelector('[data-diffnote-attach-status]').textContent.includes('を添付しました')"))
        self.assertIn("「notes.txt」", b.text("[data-diffnote-attach-status]"))
        self.assertRegex(b.js(f"document.querySelector({json.dumps(box)}).value"), r"\[notes\.txt\]\(diffnote-file:[0-9a-f]{64}\)")
        self.assertEqual(len([n for n in harness.zip_names(self.review) if n.startswith("attachments/")]), 1)
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        link = f"#{card} .diffnote-comment__body a.diffnote-attachment"
        self.assertTrue(b.wait_exists(link))
        self.assertEqual(b.js(f"document.querySelector({json.dumps(link)}).getAttribute('download')"), "notes.txt")
        # (Relative to the page: a host that forwards the port may serve it under a path of its own.)
        href = b.js(f"document.querySelector({json.dumps(link)}).getAttribute('href')")
        self.assertTrue(href.startswith("api/attachments/"), href)
        got = b.js("fetch(%s).then(async r => [r.headers.get('content-disposition'), r.headers.get('content-type'), await r.text()])" % json.dumps(href))
        self.assertTrue(got[0].startswith("attachment;"), got)
        self.assertEqual(got[1], "application/octet-stream")
        self.assertEqual(got[2], "hello attachment")
        # The export has it inside, still to be saved.
        exported = b.js("fetch('/export').then(r => r.text())")
        self.assertIn("data:application/octet-stream;base64,", exported)
        path = os.path.join(self.fresh("export"), "with-file.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(exported)
        b.open(pathlib.Path(path).as_uri(), ready="!!document.querySelector('a.diffnote-attachment')")
        self.assertTrue(b.js("document.querySelector('a.diffnote-attachment').getAttribute('href').startsWith('data:application/octet-stream;base64,')"))
        self.assertEqual(b.js("document.querySelector('a.diffnote-attachment').getAttribute('download')"), "notes.txt")

    def test_a_file_dropped_on_a_box_is_attached_and_the_box_says_it_can_take_it(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        js = """(function(sel, type){
          var dt = new DataTransfer(); dt.items.add(new File([new TextEncoder().encode('dropped data')], 'dropped.txt', {type: 'text/plain'}));
          var ta = document.querySelector(sel);
          var ev = new DragEvent(type, {dataTransfer: dt, bubbles: true, cancelable: true});
          ta.dispatchEvent(ev);
          return [ev.defaultPrevented, ta.classList.contains('is-dropping')];
        })(%s, %s)"""
        over = b.js(js % (json.dumps(box), json.dumps("dragover")))
        self.assertEqual(over, [True, True], "the browser is told it may drop here, and the box shows it")
        b.js(js % (json.dumps(box), json.dumps("dragleave")))
        self.assertFalse(b.js(f"document.querySelector({json.dumps(box)}).classList.contains('is-dropping')"))
        dropped = b.js(js % (json.dumps(box), json.dumps("drop")))
        self.assertEqual(dropped[0], True, "the browser does not open the file itself")
        self.assertTrue(b.wait("!!document.querySelector('[data-diffnote-attach-status]') && document.querySelector('[data-diffnote-attach-status]').textContent.includes('「dropped.txt」を添付しました')"))
        self.assertRegex(b.js(f"document.querySelector({json.dumps(box)}).value"), r"\[dropped\.txt\]\(diffnote-file:[0-9a-f]{64}\)")

    def test_a_file_over_the_reviews_limit_is_told_so_and_not_sent(self):
        self.serve()
        b = self.b
        self.assertEqual(b.js("JSON.parse(document.getElementById('diffnote-data').textContent).attachment_limit"), 5 * 1024 * 1024)
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        b.js("""(function(sel){
          var dt = new DataTransfer(); dt.items.add(new File([new Uint8Array(6 * 1024 * 1024)], 'big.bin', {type: 'application/octet-stream'}));
          var ta = document.querySelector(sel); ta.focus();
          ta.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
        })(%s)""" % json.dumps(box))
        self.assertTrue(b.wait("!!document.querySelector('.is-failed[data-diffnote-attach-status]')"))
        said = b.text("[data-diffnote-attach-status]")
        self.assertIn("big.bin", said)
        self.assertIn("超えています", said)
        self.assertEqual([n for n in harness.zip_names(self.review) if n.startswith("attachments/")], [], "nothing was sent")


class ImageZoom(ServedCase):
    """An image in a comment, shown by itself over the page."""

    def comment_with_a_picture(self, width, height):
        """Writes a comment showing a picture of that size, and gives back the
        card it is in."""
        b = self.b
        card = self.card("mul の型")
        ident = b.js("""(async function () {
          var c = document.createElement('canvas'); c.width = %d; c.height = %d;
          var g = c.getContext('2d'); g.fillStyle = '#1f77b4'; g.fillRect(0, 0, c.width, c.height);
          var blob = await new Promise(function (r) { c.toBlob(r, 'image/png'); });
          return (await Diffnote.api.upload(blob)).id;
        })()""" % (width, height))
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, f"![再現時の画面](diffnote-image:{ident})")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('img.diffnote-image')"))
        return card

    def test_a_line_after_a_picture_comes_right_under_it(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        ident = b.js("""(async function () {
          var c = document.createElement('canvas'); c.width = 40; c.height = 20;
          var blob = await new Promise(function (r) { c.toBlob(r, 'image/png'); });
          return (await Diffnote.api.upload(blob)).id;
        })()""")
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, f"![図](diffnote-image:{ident})\n続きの文")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('img.diffnote-image')"))
        # No break after the picture (it is a line of its own): the words are
        # the next line, not one more down.
        shown = b.js(f"""(function () {{
          var img = [...document.getElementById({card!r}).querySelectorAll('img.diffnote-image')].pop();
          var p = img.parentElement;
          var words = [...p.childNodes].filter(function (n) {{ return n.nodeType === 3 && n.data.indexOf('続き') >= 0; }})[0];
          var r = document.createRange(); r.selectNodeContents(words);
          var text = r.getBoundingClientRect();
          return {{ br: !!(img.nextSibling && img.nextSibling.nodeName === 'BR'), gap: Math.round(text.top - img.getBoundingClientRect().bottom), line: parseFloat(getComputedStyle(p).lineHeight) }};
        }})()""")
        self.assertFalse(shown["br"], shown)
        self.assertLess(shown["gap"], shown["line"], shown)

    def test_a_picture_opens_by_itself_at_its_own_size_and_escape_closes_it(self):
        self.serve()
        b = self.b
        card = self.comment_with_a_picture(700, 300)
        thumb = f"#{card} img.diffnote-image"
        self.assertTrue(b.wait(f"document.querySelector({json.dumps(thumb)}).complete"))
        b.click(thumb)
        self.assertTrue(b.wait_exists("[data-diffnote-zoom]"))
        self.assertEqual(
            b.js("document.querySelector('[data-diffnote-zoom-image]').src"),
            b.js(f"document.querySelector({json.dumps(thumb)}).src"),
            "the same picture")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-zoom-image]').complete"))
        self.assertEqual(
            b.js("(function(){var i=document.querySelector('[data-diffnote-zoom-image]'); return [i.clientWidth, i.naturalWidth]})()"),
            [700, 700], "at its own size, not the comment's width")
        self.assertEqual(b.js("document.body.style.overflow"), "hidden", "the page behind doesn't scroll")
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-zoom]')"))
        self.assertEqual(b.js("document.body.style.overflow"), "", "and scrolls again after")

    def test_one_too_big_for_the_window_can_be_fitted_to_it_and_back(self):
        self.serve()
        b = self.b
        card = self.comment_with_a_picture(2400, 1800)
        b.click(f"#{card} img.diffnote-image")
        self.assertTrue(b.wait_exists("[data-diffnote-zoom-image]"))
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-zoom-image]').complete"))
        self.assertEqual(b.js("document.querySelector('[data-diffnote-zoom-image]').clientWidth"), 2400)
        b.click("[data-diffnote-zoom-image]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-zoom]').classList.contains('is-fitted')"))
        self.assertLess(b.js("document.querySelector('[data-diffnote-zoom-image]').clientWidth"), 2400)
        self.assertTrue(b.exists("[data-diffnote-zoom]"), "pressing it fits it, it doesn't close")
        b.click("[data-diffnote-zoom-image]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-zoom-image]').clientWidth === 2400"))

    def test_it_works_in_an_exported_page_opened_from_a_file(self):
        self.serve()
        b = self.b
        self.comment_with_a_picture(500, 250)
        exported = b.js("fetch('/export').then(r => r.text())")
        path = os.path.join(self.fresh("export"), "with-picture.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(exported)
        b.open(pathlib.Path(path).as_uri(), ready="!!document.querySelector('img.diffnote-image')")
        self.assertTrue(b.js("document.querySelector('img.diffnote-image').src.startsWith('data:image/png')"),
                        "the picture is in the page, not at an address")
        self.assertTrue(b.wait("document.querySelector('img.diffnote-image').complete"))
        b.click("img.diffnote-image")
        self.assertTrue(b.wait_exists("[data-diffnote-zoom]"))
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-zoom-image]').complete"))
        self.assertEqual(
            b.js("(function(){var i=document.querySelector('[data-diffnote-zoom-image]'); return [i.clientWidth, i.naturalWidth]})()"),
            [500, 500], "at its own size, with no server to ask")
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-zoom]')"))

    def test_pressing_one_that_fits_the_window_closes_it(self):
        self.serve()
        b = self.b
        card = self.comment_with_a_picture(700, 300)
        b.click(f"#{card} img.diffnote-image")
        self.assertTrue(b.wait_exists("[data-diffnote-zoom-image]"))
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-zoom-image]').complete"))
        self.assertEqual(b.js("getComputedStyle(document.querySelector('[data-diffnote-zoom-image]')).cursor"), "zoom-out")
        b.click("[data-diffnote-zoom-image]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-zoom]')"), "the cursor said so")

    def test_the_close_button_and_the_space_around_it_close_it(self):
        self.serve()
        b = self.b
        card = self.comment_with_a_picture(400, 200)
        b.click(f"#{card} img.diffnote-image")
        self.assertTrue(b.wait_exists("[data-diffnote-zoom-close]"))
        b.click("[data-diffnote-zoom-close]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-zoom]')"))
        b.click(f"#{card} img.diffnote-image")
        self.assertTrue(b.wait_exists("[data-diffnote-zoom]"))
        b.click("[data-diffnote-zoom]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-zoom]')"), "the space around it closes it too")


class Timeline(ServedCase):
    """タイムライン: the review's own log, read in order."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        repo = os.path.join(cls.root, "tl-repo")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        body = "".join("line %d\n" % n for n in range(1, 13))
        harness.write(repo, "calc.py", body)
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "はじめのコミット")
        harness.git(repo, "tag", "c1")
        harness.write(repo, "calc.py", body.replace("line 7\n", "line seven\n"))
        harness.git(repo, "commit", "-q", "-am",
                    "7 行目を書き直した\n\n数字のままだと読みづらかったため。\n\nCo-Authored-By: 誰か <x@example.com>")
        harness.git(repo, "tag", "c2")
        cls.timeline_review = os.path.join(cls.root, "tl.diffnote")
        harness.review_of(repo, cls.timeline_review, "c2", base="c1", author="共田", comments=[
            {"global": True, "body": "全体としてよさそうです"},
            {"file": "calc.py", "line": "line seven", "resolve": True,
             "body": "ここは数字のままでもよいのでは。"},
        ])

    def open_timeline(self):
        b = self.b
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        b.click("[data-diffnote-screen-nav='timeline']")
        self.assertTrue(b.wait_exists("[data-diffnote-timeline-pane]"))

    def test_the_entries_are_drawn_with_the_commits_each_revision_brought(self):
        # What the entries are is the model's (`tests/cli.rs`); their order and
        # folding into runs, `ui/src/test/days.test.js`. Here: that it is drawn.
        self.serve(self.timeline_review)
        b = self.b
        self.open_timeline()
        kinds = b.js("[...document.querySelectorAll('[data-diffnote-timeline]')].map(e => e.dataset.diffnoteTimeline)")
        self.assertEqual((kinds[0], kinds[-1]), ("resolved", "started"))
        self.assertIn("comments", kinds, "a run of comments by one person is one line")
        # The commits of the revision, with what they said folded away.
        self.assertEqual(b.count("[data-diffnote-commit]"), 1, "the one commit c1..c2 brought")
        row = "[data-diffnote-commit]"
        self.assertIn("7 行目を書き直した", b.text(row))
        self.assertFalse(b.js("document.querySelector(%s).open" % json.dumps(row + " details")),
                         "the message is folded until it is asked for")
        b.js("document.querySelector(%s).open = true" % json.dumps(row + " details"))
        self.assertTrue(b.wait("!!document.querySelector('%s .diffnote-timeline__body')" % row))
        self.assertIn("数字のままだと", b.text(row + " .diffnote-timeline__body"))
        self.assertNotIn("Co-Authored-By", b.text(row + " .diffnote-timeline__body"),
                         "the trailers are apart from what was written")
        self.assertIn("Co-Authored-By", b.text(row + " .diffnote-timeline__trailers"))
        self.assertIn("calc.py", b.text(row + " [data-diffnote-commit-files]"))

    def test_an_entry_leads_to_what_it_is_about(self):
        self.serve(self.timeline_review)
        b = self.b
        self.open_timeline()
        # A run of comments opens onto the comments in it.
        b.js("document.querySelector('[data-diffnote-timeline-run]').open = true")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-timeline-thread]').length > 1"))
        b.click("[data-diffnote-timeline-thread]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"), "the screen closes")
        self.assertTrue(b.wait("location.hash.includes('thread')"), "and the address says where it went")
        # And a revision entry goes to that revision's tab.
        self.open_timeline()
        b.click("[data-diffnote-timeline-revision]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))
        self.assertTrue(b.wait("!!document.querySelector('%s')" % CUR))


class AttachmentsScreen(ServedCase):
    """The 添付 section of the settings screen: what the comments have
    attached, what uses it, and taking one out."""

    def attach(self, kind, name, content, mime=None, base64=False):
        """Attaches through the page's own calls (what pasting ends up doing),
        and gives back the id it is stored under."""
        made = "new Blob([bytes], {type: %s})" % json.dumps(mime or "application/octet-stream")
        call = ("Diffnote.api.upload(%s)" % made) if kind == "image" else (
            "Diffnote.api.uploadFile(%s, %s)" % (made, json.dumps(name)))
        return self.b.js("""(function () {
          var bytes = %s ? Uint8Array.from(atob(%s), function (c) { return c.charCodeAt(0); })
                         : new TextEncoder().encode(%s);
          return %s.then(function (r) { return r.id; });
        })()""" % ("true" if base64 else "false", json.dumps(content),
                   json.dumps(content), call))

    def open_attachments(self, rows):
        """Opens the 添付 section and waits for the `rows` it should list (the
        screen asks for a fresh model as it opens: an upload doesn't bring
        one)."""
        b = self.b
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        b.click("[data-diffnote-screen-nav='attachments']")
        self.assertTrue(b.wait_exists("[data-diffnote-attachments-pane]"))
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-attached]').length === %d" % rows))

    def stored_images(self):
        return [n for n in harness.zip_names(self.review) if n.startswith("images/")]

    def rows(self):
        return self.b.js("""[...document.querySelectorAll('[data-diffnote-attached]')].map(function (li) {
          return { id: li.dataset.diffnoteAttached, text: li.textContent,
                   unused: !!li.querySelector('[data-diffnote-attached-unused]'),
                   uses: [...li.querySelectorAll('[data-diffnote-attached-use]')].map(function (u) { return u.textContent; }) };
        })""")

    def test_everything_attached_is_listed_with_what_uses_it_unused_first(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        shown = self.attach("image", "shot.png", PNG_1X1, "image/png", base64=True)
        saved = self.attach("file", "ログ.zip", "PK an archive", "application/zip")
        spare = self.attach("image", "spare.svg", SVG_OK, "image/svg+xml")
        self.write(box, f"見てください ![再現時の画面](diffnote-image:{shown}) と [ログ.zip](diffnote-file:{saved})")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('img.diffnote-image')"))
        # The order and the names are `ui/src/test/attached.test.js`; here,
        # that the screen is drawn from what the review holds.
        self.open_attachments(3)
        by_id = {r["id"]: r for r in self.rows()}
        self.assertTrue(by_id[spare]["unused"])
        self.assertIn("未使用", by_id[spare]["text"])
        self.assertFalse(by_id[shown]["unused"] or by_id[saved]["unused"])
        self.assertIn("再現時の画面", by_id[shown]["text"])
        self.assertIn("image/png", by_id[shown]["text"])
        self.assertEqual(len(by_id[shown]["uses"]), 1)
        self.assertRegex(by_id[shown]["uses"][0], r"^\S+:\d", "a use says where that comment is")
        # An image is shown as itself; a download is offered for each.
        self.assertTrue(b.wait(f"document.querySelector('[data-diffnote-attached=\"{shown}\"] img').naturalWidth === 1"))
        self.assertEqual(b.count("[data-diffnote-attached-download]"), 3)
        self.assertEqual(
            b.js(f"document.querySelector('[data-diffnote-attached-download=\"{saved}\"]').getAttribute('download')"),
            "ログ.zip", "a file keeps the name the comment gives it")

    def test_an_image_can_be_looked_at_by_itself(self):
        # The thumbnail is 48px: the only way to tell what it is is to open it.
        self.serve()
        b = self.b
        shown = self.attach("image", "shot.png", PNG_1X1, "image/png", base64=True)
        self.open_attachments(1)
        b.click(f"[data-diffnote-attached-zoom='{shown}']")
        self.assertTrue(b.wait_exists("[data-diffnote-zoom-image]"))
        self.assertEqual(
            b.js("document.querySelector('[data-diffnote-zoom-image]').src"),
            b.js(f"document.querySelector('[data-diffnote-attached=\"{shown}\"] img').src"),
            "the same picture the row shows")
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-zoom]')"))
        self.assertTrue(b.exists("[data-diffnote-attachments-pane]"), "and the screen is still there")

    def test_a_use_goes_to_the_comment_that_shows_it(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        shown = self.attach("image", "shot.png", PNG_1X1, "image/png", base64=True)
        self.write(box, f"![図](diffnote-image:{shown})")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('img.diffnote-image')"))
        self.open_attachments(1)
        where = b.text("[data-diffnote-attached-use]")
        self.assertTrue(where, "the comment's place is the link")
        b.click("[data-diffnote-attached-use]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"), "the screen closes")
        self.assertTrue(b.wait(f"location.hash.includes('thread')"), "and the address says where it went")

    def test_an_attachment_is_deleted_after_confirming_and_the_comment_is_left_as_written(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        shown = self.attach("image", "shot.png", PNG_1X1, "image/png", base64=True)
        self.write(box, f"![図](diffnote-image:{shown})")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('img.diffnote-image')"))
        self.open_attachments(1)
        # Asked about first, and giving up leaves it alone.
        b.click(f"[data-diffnote-attached-delete='{shown}']")
        self.assertTrue(b.wait_exists("[data-diffnote-attached-warn]"))
        self.assertIn("リンクは切れた", b.text("[data-diffnote-attached-warn]"), "it says what deleting does")
        b.js("document.querySelector('[data-diffnote-attached-warn] .diffnote-button:not([data-diffnote-attached-delete-ok])').click()")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-attached-warn]')"))
        self.assertEqual(len(self.stored_images()), 1)
        # Confirmed: gone from the bundle and from the list, the comment as it was.
        b.click(f"[data-diffnote-attached-delete='{shown}']")
        b.click("[data-diffnote-attached-delete-ok]")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-attached]').length === 0"))
        self.assertEqual(self.stored_images(), [])
        self.assertIn(f"diffnote-image:{shown}", recorded(self.review), "what was written stays written")
        # The comment still says what it said; the image it named is just gone.
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait(f"!!document.getElementById({card!r}).querySelector('img.diffnote-image')"))
        self.assertEqual(
            b.js(f"fetch(document.getElementById({card!r}).querySelector('img.diffnote-image').src, {{cache: 'reload'}}).then(r => r.status)"),
            404, "and the server no longer has it")


class Quoting(ServedCase):
    """Quoting a comment (or what was chosen in it) in the reply box of its thread."""

    def select(self, card, start, end):
        """Chooses characters of the first paragraph of the first comment, as a mouse would."""
        return self.b.js("""(function(id, start, end){
          var body = document.getElementById(id).querySelector('.diffnote-comment__body');
          var node = body.querySelector('p').firstChild;
          var r = document.createRange(); r.setStart(node, start); r.setEnd(node, end);
          var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
          body.dispatchEvent(new MouseEvent('mouseup', {bubbles: true}));
          return node.data.slice(start, end);
        })(%s, %d, %d)""" % (json.dumps(card), start, end))

    def test_what_is_chosen_in_a_comment_is_offered_as_a_quotation_for_a_reply(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.assertFalse(b.exists("[data-diffnote-quote-selection]"))
        chosen = self.select(card, 5, 9)
        self.assertEqual(chosen, "型を確認")
        self.assertTrue(b.wait_exists("[data-diffnote-quote-selection]"), "offered next to what was chosen")
        b.click("[data-diffnote-quote-selection]")
        self.assertEqual(b.value(box), "> 型を確認\n\n")
        self.assertTrue(b.js(f"document.activeElement === document.querySelector({json.dumps(box)})"), "ready to be written under")
        self.assertFalse(b.exists("[data-diffnote-quote-selection]"), "and the offer is gone")
        # Another goes after what is there.
        self.write(box, "> 型を確認\n\nはい。\n")
        self.select(card, 0, 3)
        self.assertTrue(b.wait_exists("[data-diffnote-quote-selection]"))
        b.click("[data-diffnote-quote-selection]")
        self.assertEqual(b.value(box), "> 型を確認\n\nはい。\n\n> mul\n\n")
        # Nothing chosen, nothing offered.
        b.js("window.getSelection().removeAllRanges()")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-quote-selection]')"))

    def test_the_whole_comment_can_be_quoted_from_its_menu_as_it_was_written(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        b.click(f"#{card} [data-diffnote-comment]:not([data-diffnote-mine]) [data-diffnote-quote]")
        self.assertEqual(b.value(box), "> mul の型を確認してください。\n\n")
        # Sent, it is a quotation in the thread.
        self.write(box, b.value(box) + "確認しました。")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        quote = f"#{card} .diffnote-comment__body blockquote"
        self.assertTrue(b.wait_exists(quote))
        self.assertIn("mul の型を確認してください。", b.text(quote))

    def test_a_quotation_is_a_bar_and_quieter_text_not_only_an_indent(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, "> 引用されたことば\n\n本文")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        quote = f"#{card} .diffnote-comment__body blockquote"
        self.assertTrue(b.wait_exists(quote))
        style = b.js("(() => { const q = getComputedStyle(document.querySelector(%s)); const p = getComputedStyle(document.querySelector(%s).closest('.diffnote-comment__body')); return {bar: q.borderLeftWidth, style: q.borderLeftStyle, pad: q.paddingLeft, color: q.color, body: p.color}; })()" % (json.dumps(quote), json.dumps(quote)))
        self.assertEqual(style["bar"], "4px")
        self.assertEqual(style["style"], "solid")
        self.assertEqual(style["pad"], "14px")
        self.assertNotEqual(style["color"], style["body"], "quieter than the text under it")


class BoxesGrowWithWhatIsWritten(ServedCase):
    def height(self, selector):
        return self.b.js("document.querySelector(%s).offsetHeight" % json.dumps(selector))

    def test_a_box_grows_and_shrinks_with_the_lines_and_stops_at_half_the_window(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        start = self.height(box)
        self.write(box, "\n".join(f"行 {n}" for n in range(1, 9)))
        grown = self.height(box)
        self.assertGreater(grown, start + 80, "eight lines are shown, not two and a scroll bar")
        self.assertFalse(b.js("(e => e.scrollHeight > e.clientHeight + 1)(document.querySelector(%s))" % json.dumps(box)), "all of it is in view")
        # Fewer lines: smaller again, to what it started as.
        self.write(box, "一行だけ")
        self.assertLessEqual(self.height(box), start + 2)
        # A wrapped line counts as lines too.
        self.write(box, "長い行 " * 300)
        self.assertGreater(self.height(box), start + 40)
        # Very many: it stops at half the window, and scrolls.
        self.write(box, "\n".join(f"行 {n}" for n in range(1, 200)))
        limit = b.js("innerHeight * 0.5")
        self.assertLessEqual(self.height(box), limit + 2)
        self.assertTrue(b.js("(e => e.scrollHeight > e.clientHeight + 1)(document.querySelector(%s))" % json.dumps(box)))

    def test_the_box_for_a_new_comment_and_for_editing_grow_too(self):
        self.serve()
        b = self.b
        b.click(f"{CUR} [data-diffnote-add=global]")
        box = ".diffnote-compose textarea[placeholder^='コメントを書く']"
        self.assertTrue(b.wait_exists(box))
        start = self.height(box)
        self.write(box, "\n".join(["あ"] * 7))
        self.assertGreater(self.height(box), start + 60)
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-compose-wrap')"))
        # Editing what was written (seven lines): opens as tall as they are.
        b.click("[data-diffnote-global] [data-diffnote-mine] [data-diffnote-edit]")
        edit = "[data-diffnote-edit-form] textarea"
        self.assertTrue(b.wait_exists(edit))
        self.assertGreater(self.height(edit), start + 60)
        self.assertFalse(b.js("(e => e.scrollHeight > e.clientHeight + 1)(document.querySelector(%s))" % json.dumps(edit)))


class EmojiTable(ServedCase):
    def test_the_table_hangs_over_the_page_and_the_file_under_it_does_not_move(self):
        # A file's diff scrolls sideways, which makes it a box that clips
        # both ways: a table opened inside it would be cut off, would give
        # that file a scrollbar, and taking the cursor to the search box
        # would scroll the file out from under the reader.
        self.serve()
        b = self.b
        card = self.card("mul の型")
        form = f"#{card} .diffnote-reply"
        scroller = f"#{card}"
        b.js(f"document.querySelector({json.dumps(form)}).scrollIntoView({{block: 'end'}})")
        b.settle()
        room = lambda: b.js("(() => { const s = document.querySelector('%s').closest('.diffnote-diff-scroll');"
                            " return s ? [s.scrollHeight - s.clientHeight, s.scrollTop] : null; })()" % scroller)
        where = lambda: b.js("[window.scrollY, window.scrollX]")
        before, page = room(), where()
        b.click(f"{form} [data-diffnote-emoji-button]")
        self.assertTrue(b.wait_exists("[data-diffnote-emoji-panel]"))
        self.assertTrue(b.wait("document.activeElement === document.querySelector('[data-diffnote-emoji-search]')"))
        self.assertEqual(where(), page, "nothing was scrolled to show it")
        if before is not None:
            self.assertEqual(room(), before, "and the file it is over gained no scrolling of its own")
        # It is over the page, not inside the file, and all of it is in view.
        fits = b.js("""(() => {
          const p = document.querySelector('[data-diffnote-emoji-panel]').getBoundingClientRect();
          return [getComputedStyle(document.querySelector('[data-diffnote-emoji-panel]')).position,
                  p.top >= 0 && p.bottom <= innerHeight, p.left >= 0 && p.right <= innerWidth];
        })()""")
        self.assertEqual(fits, ["fixed", True, True], fits)

    def test_an_emoji_is_chosen_from_a_table_and_put_where_the_cursor_is(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        form = f"#{card} .diffnote-reply"
        box = f"{form} textarea"
        self.write(box, "前後")
        b.js(f"(e => {{ e.focus(); e.setSelectionRange(1, 1); }})(document.querySelector({json.dumps(box)}))")
        b.click(f"{form} [data-diffnote-emoji-button]")
        self.assertTrue(b.wait_exists("[data-diffnote-emoji-panel]"))
        self.assertTrue(b.wait("document.activeElement === document.querySelector('[data-diffnote-emoji-search]')"), "ready to search")
        # All of them at first, the reaction ones first; a word narrows them.
        total = b.count("[data-diffnote-emoji]")
        self.assertGreaterEqual(total, 100)
        self.assertEqual(b.js("[...document.querySelectorAll('[data-diffnote-emoji]')].slice(0, 8).map(e => e.textContent).join('')"), "👍👎😄🎉😕❤️🚀👀")
        self.write_search("バグ")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-emoji]').length < 6"))
        b.click("[data-diffnote-emoji=bug]")
        self.assertFalse(b.exists("[data-diffnote-emoji-panel]"), "the table is shut")
        self.assertEqual(b.value(box), "前🐛後")
        self.assertTrue(b.js(f"document.activeElement === document.querySelector({json.dumps(box)})"), "back in the box")
        self.assertEqual(b.js(f"document.querySelector({json.dumps(box)}).selectionStart"), 3, "after the emoji (a UTF-16 count: 前 is one, 🐛 two)")

    def test_enter_takes_the_first_found_and_escape_shuts_the_table_and_a_miss_is_told(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        form = f"#{card} .diffnote-reply"
        box = f"{form} textarea"
        b.click(f"{form} [data-diffnote-emoji-button]")
        self.assertTrue(b.wait_exists("[data-diffnote-emoji-search]"))
        self.write_search("zzzz")
        self.assertTrue(b.wait_exists(".diffnote-emoji__none"))
        self.write_search(":tada:")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-emoji]').length === 1"))
        b.js("document.querySelector('[data-diffnote-emoji-search]').dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true, cancelable: true}))")
        self.assertTrue(b.wait(f"document.querySelector({json.dumps(box)}).value === '🎉'"))
        b.click(f"{form} [data-diffnote-emoji-button]")
        self.assertTrue(b.wait_exists("[data-diffnote-emoji-panel]"))
        b.settle()  # (the table listens for Escape once it has been drawn)
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-emoji-panel]')"))
        self.assertEqual(b.value(box), "🎉", "nothing was added")

    def test_a_shortcode_is_shown_as_its_emoji_and_the_text_stays_as_written(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, "承認 :+1: :tada: 時刻 12:30:45 :nope: `:bug:`")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        body = f"#{card} [data-diffnote-mine] .diffnote-comment__body"
        self.assertTrue(b.wait(f"!document.querySelector('.is-pending') && !!document.querySelector({json.dumps(body)})"))
        self.assertEqual(b.text(body), "承認 👍 🎉 時刻 12:30:45 :nope: :bug:", "code is left as it is")
        self.assertIn(":+1: :tada:", recorded(self.review), "what was written is what is kept")
        # The same in a page that only shows the review.
        exported = b.js("fetch('/export').then(r => r.text())")
        path = os.path.join(self.fresh("export"), "emoji.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(exported)
        b.open(pathlib.Path(path).as_uri(), ready="!!document.querySelector('.diffnote-comment__body')")
        self.assertTrue(b.js("[...document.querySelectorAll('.diffnote-comment__body')].some(e => e.textContent.includes('承認 👍 🎉'))"))

    def test_the_buttons_above_a_box_do_not_touch_it(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        b.click(f"{CUR} [data-diffnote-add=global]")
        gap = lambda box: b.js("(() => { const t = document.querySelector(%s); const bar = t.closest('form').querySelector('.diffnote-attach-bar').getBoundingClientRect(); return t.getBoundingClientRect().top - bar.bottom; })()" % json.dumps(box))
        composer = ".diffnote-compose textarea[placeholder^='コメントを書く']"
        self.assertTrue(b.wait_exists(composer))
        self.assertGreaterEqual(gap(composer), 3, "a new comment")
        self.assertGreaterEqual(gap(f"#{card} .diffnote-reply textarea"), 3, "a reply")

    def write_search(self, text):
        self.b.js("var t=document.querySelector('[data-diffnote-emoji-search]'); Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(t,%s); t.dispatchEvent(new Event('input',{bubbles:true}))" % json.dumps(text))
        self.b.settle()


class ReactionsToComments(ServedCase):
    def first(self, card):
        return f"#{card} [data-diffnote-comment]:not([data-diffnote-mine])"

    def add_through_the_table(self, comment, code):
        b = self.b
        b.click(f"{comment} [data-diffnote-emoji-button=react]")
        self.assertTrue(b.wait_exists("[data-diffnote-emoji-panel]"))
        b.click(f"[data-diffnote-emoji-panel] [data-diffnote-emoji='{code}']")

    def has_file(self):
        return "reactions.json" in harness.zip_names(self.review)

    def test_a_reaction_is_added_from_the_table_marked_as_mine_and_taken_back_by_pressing_it(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        comment = self.first(card)
        self.assertFalse(b.exists(f"{comment} [data-diffnote-reaction]"))
        self.add_through_the_table(comment, "tada")
        chip = f"{comment} [data-diffnote-reaction='🎉']"
        self.assertTrue(b.wait_exists(chip))
        self.assertEqual(b.text(chip), "🎉1")
        self.assertTrue(b.js(f"document.querySelector({json.dumps(chip)}).classList.contains('is-mine')"))
        self.assertIn("検証者", b.js(f"document.querySelector({json.dumps(chip)}).title"), "who")
        self.assertTrue(self.has_file(), "kept in the review")
        self.assertFalse(b.exists("[data-diffnote-emoji-panel]"), "the table is shut")
        # Pressed again: taken back, and nothing is kept.
        b.click(chip)
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(chip)})"))
        self.assertFalse(self.has_file())

    def test_the_same_reaction_of_another_name_counts_and_the_names_are_in_the_tip(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        comment = self.first(card)
        self.add_through_the_table(comment, "+1")
        chip = f"{comment} [data-diffnote-reaction='👍']"
        self.assertTrue(b.wait_exists(chip))
        # Signed in as another name (the user settings screen changes it).
        self.set_author_via_user_settings("別の人")
        self.addCleanup(lambda: os.path.exists(self.user_config_file()) and os.remove(self.user_config_file()))
        self.assertFalse(b.js(f"document.querySelector({json.dumps(chip)}).classList.contains('is-mine')"), "not this name's")
        b.click(chip)
        self.assertTrue(b.wait(f"document.querySelector({json.dumps(chip)}).textContent === '👍2'"))
        self.assertTrue(b.js(f"document.querySelector({json.dumps(chip)}).classList.contains('is-mine')"))
        tip = b.js(f"document.querySelector({json.dumps(chip)}).title")
        self.assertIn("検証者、別の人", tip)

    def test_a_page_that_only_shows_the_review_shows_the_reactions_and_cannot_add(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.add_through_the_table(self.first(card), "rocket")
        self.assertTrue(b.wait_exists(f"{self.first(card)} [data-diffnote-reaction='🚀']"))
        exported = b.js("fetch('/export').then(r => r.text())")
        path = os.path.join(self.fresh("export"), "reactions.html")
        with open(path, "w", encoding="utf-8") as f:
            f.write(exported)
        b.open(pathlib.Path(path).as_uri(), ready="!!document.querySelector('[data-diffnote-reaction]')")
        self.assertEqual(b.js("document.querySelector('[data-diffnote-reaction]').textContent"), "🚀1")
        self.assertEqual(b.count("button[data-diffnote-reaction]"), 0, "only marks")
        self.assertFalse(b.exists("[data-diffnote-emoji-button]"), "nothing to add with")


class ThreadsOnFilesAndTheReview(ServedCase):
    def test_a_review_wide_thread_is_added_to_its_place(self):
        self.serve()
        b = self.b
        before = b.count(f"{CUR} [data-diffnote-global] .diffnote-thread")
        b.click(f"{CUR} [data-diffnote-add=global]")
        self.assertEqual(b.text(".diffnote-compose__where"), "レビュー全体へのコメント")
        self.write(".diffnote-compose textarea", "全体の方針について")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait(f"document.querySelectorAll('{CUR} [data-diffnote-global] .diffnote-thread').length === {before + 1} && !document.querySelector('.diffnote-compose-wrap')"))
        self.assertTrue(self.same_page())
        self.assertIn("全体の方針について", recorded(self.review))

    def test_a_table_and_struck_out_text_are_drawn_and_html_in_a_cell_is_text(self):
        self.serve()
        b = self.b
        b.click(f"{CUR} [data-diffnote-add=global]")
        self.write(".diffnote-compose textarea", "~~古い~~ 新しい\n\n|名前|値|\n|:-|-:|\n|x|1|\n|y|<b id=evil>|")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        body = f"{CUR} [data-diffnote-global] .diffnote-comment__body"
        self.assertTrue(b.wait(f"!!document.querySelector({json.dumps(body + ' table')})"))
        self.assertEqual(b.js(f"document.querySelector({json.dumps(body + ' del')}).textContent"), "古い")
        self.assertEqual(b.count(body + " table th"), 2)
        self.assertEqual(b.count(body + " table tr"), 3)
        self.assertEqual(b.js(f"document.querySelectorAll({json.dumps(body + ' table td')})[0].style.textAlign"), "left")
        self.assertEqual(b.js(f"document.querySelectorAll({json.dumps(body + ' table td')})[1].style.textAlign"), "right")
        self.assertFalse(b.exists("#evil"), "HTML in a cell is not an element")
        self.assertIn("<b id=evil>", b.js(f"document.querySelector({json.dumps(body + ' table')}).textContent"))

    def test_lines_of_a_file_that_is_new_can_be_commented_on(self):
        repo = os.path.join(self.root, "newfile")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        harness.write(repo, "old.txt", "old\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1")
        harness.git(repo, "tag", "c1")
        harness.write(repo, "new.txt", "".join(f"line {n}\n" for n in range(1, 8)))
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c2")
        harness.git(repo, "tag", "c2")
        master = os.path.join(self.root, "newfile.diffnote")
        harness.review_of(repo, master, "c2", base="c1", comments=[
            {"file": "new.txt", "line": "line 1", "body": "x"},
        ])
        self.serve(master)
        b = self.b
        row = lambda n: f"{CUR} table[data-diffnote-file='new.txt'] tr[data-diffnote-new='{n}'] .diffnote-line__gutter-new"
        b.choose_lines(row(4), row(7))
        self.assertTrue(b.wait_exists(".diffnote-compose"))
        self.write(".diffnote-compose textarea", "新しいファイルへ")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-compose-wrap')"))
        self.assertIn("new.txt:4-7", recorded(self.review))

    def test_a_file_thread_is_added_to_the_file_and_the_box_can_be_closed_with_escape(self):
        self.serve()
        b = self.b
        file = f"{CUR} section.diffnote-file[data-diffnote-file='calc.py']"
        b.click(f"{file} [data-diffnote-file-menu]")  # (the file's menu, then its item)
        b.click(f"{file} [data-diffnote-add=file]")
        self.assertEqual(b.text(".diffnote-compose__where"), "calc.py へのコメント")
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('.diffnote-compose-wrap')"))
        b.click(f"{file} [data-diffnote-file-menu]")  # (the file's menu, then its item)
        b.click(f"{file} [data-diffnote-add=file]")
        self.write(".diffnote-compose textarea", "ファイル全体について")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        cards = f"{file} > details > .diffnote-thread"
        self.assertTrue(b.wait(f"document.querySelectorAll({json.dumps(cards)}).length === 1"))
        self.assertEqual(b.text(cards + " .diffnote-thread__where"), "calc.py")
        self.assertTrue(any("ファイル全体: calc.py" in l for l in recorded(self.review).splitlines()))


class SideBySideLines(ServedCase):
    def serve_split(self):
        self.serve(self.login)
        self.b.js("localStorage.setItem('diffnote-layout','split')")
        self.b.reload()
        self.b.js("window.__marker='same-page'; window.__table=document.querySelector('.diffnote-diff')")
        self.assertTrue(self.b.exists(f"{CUR} {LOGIN}.diffnote-diff--split"))

    def gutter(self, side, n):
        return f"{CUR} {LOGIN} td.diffnote-line__gutter-{side}[data-diffnote-{side}='{n}']"

    def picked(self, side=None):
        cells = "td.is-picked"
        if side:
            cells += f".diffnote-cell--{'removed' if side == 'old' else 'added'}"
        return self.b.count(f"{CUR} {LOGIN} {cells}")

    def test_an_added_line_is_chosen_on_the_new_side_only(self):
        self.serve_split()
        b = self.b
        b.choose(self.gutter("new", 10))
        self.assertTrue(b.wait_exists(".diffnote-composer-row"))
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:10")
        self.assertEqual(self.picked(), 2, "its number and its text")
        self.assertEqual(b.count(f"{CUR} {LOGIN} .diffnote-cell--removed.is-picked"), 0)
        self.assertEqual(b.count(f"{CUR} {LOGIN} .diffnote-composer-row td[colspan='4']"), 1)
        self.write(".diffnote-composer-row textarea", "追加した行について")
        b.js("document.querySelector('.diffnote-composer-row .diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row')"))
        self.assertTrue(self.same_page())
        self.assertTrue(b.wait_exists(f"{CUR} {LOGIN} .diffnote-thread-row"))
        out = recorded(self.review)
        self.assertIn("追加した行について", out)
        line = [l for l in out.splitlines() if "login.ts:10" in l]
        self.assertTrue(line and "<-" not in line[0], out)

    def test_a_removed_line_is_chosen_on_the_old_side_only(self):
        self.serve_split()
        b = self.b
        b.choose(self.gutter("old", 8))
        self.assertTrue(b.wait_exists(".diffnote-composer-row"))
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:L8")
        self.assertEqual(self.picked("old"), 2)
        self.assertEqual(self.picked("new"), 0)
        self.write(".diffnote-composer-row textarea", "消した行について")
        b.js("document.querySelector('.diffnote-composer-row .diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row')"))
        self.assertTrue(any("login.ts:8" in l for l in recorded(self.review).splitlines()), recorded(self.review))

    def test_dragging_stays_on_the_side_it_started_on(self):
        self.serve_split()
        b = self.b
        b.drag(self.gutter("new", 9), self.gutter("new", 11))
        self.assertTrue(b.wait_exists(".diffnote-composer-row"))
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:9-11")
        self.assertEqual(self.picked("new"), 6, "three lines, number and text")
        self.assertEqual(self.picked("old"), 0)
        self.assertEqual(b.count(f"{CUR} {LOGIN} td.is-picked-first"), 2)
        self.assertEqual(b.count(f"{CUR} {LOGIN} td.is-picked-last"), 2)
        b.escape()
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row') && !document.querySelector('.is-picked')"))

    def test_an_unchanged_line_is_on_both_sides_and_shift_click_extends_on_the_same_side(self):
        self.serve_split()
        b = self.b
        b.click_at(self.gutter("new", 2))
        self.assertTrue(b.wait_exists(".diffnote-composer-row"))
        self.assertEqual(b.text(".diffnote-compose__where"), "src/auth/login.ts:2")
        self.assertEqual(b.count(f"{CUR} {LOGIN} td.is-picked"), 2)
        b.click_at(self.gutter("new", 4), modifiers=8)
        self.assertTrue(b.wait("document.querySelector('.diffnote-compose__where').textContent==='src/auth/login.ts:2-4'"))
        self.write(".diffnote-composer-row textarea", "書きかけ")
        # Pressing the other side starts a new choice; the draft stays.
        b.click_at(self.gutter("old", 5))
        self.assertTrue(b.wait("document.querySelector('.diffnote-compose__where').textContent!=='src/auth/login.ts:2-4'"))
        self.assertEqual(b.count(f"{CUR} {LOGIN} td.is-picked"), 2, "one cell's number and text, on the old side")
        self.assertEqual(b.value(".diffnote-composer-row textarea"), "書きかけ")

    def test_cards_between_are_not_selected_along_with_one_side(self):
        self.serve_split()
        b = self.b
        b.js("document.querySelector(\"td.diffnote-line__gutter-new[data-diffnote-new='3']\").nextElementSibling.setAttribute('data-t','x')")
        b.drag("[data-t=x]", "[data-t=x]")
        # Everything in a card (its text, the reply box, the buttons) can't be selected.
        selectable = b.js("Array.from(document.querySelectorAll('.diffnote-diff--split .diffnote-thread-row, .diffnote-diff--split .diffnote-thread-row *')).filter(function(e){return getComputedStyle(e).userSelect!=='none'}).map(function(e){return e.tagName})")
        self.assertEqual(selectable, [])
        self.assertGreater(b.count(".diffnote-diff--split .diffnote-thread-row textarea"), 0)

    def test_changing_the_layout_lets_go_of_the_choice(self):
        self.serve_split()
        b = self.b
        b.choose(self.gutter("new", 10))
        self.assertTrue(b.wait_exists(".diffnote-composer-row"))
        b.click("[data-diffnote-layout=unified]")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row') && !document.querySelector('.is-picked, .diffnote-select')"))


class ExpandLeftOutLines(ServedCase):
    """The served page asks the server for the lines a diff leaves out."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.gaps, _ = make_gaps_review(cls.root)

    def test_the_lines_come_from_the_server_a_few_at_a_time_and_all_at_once(self):
        self.serve(self.gaps)
        b = self.b
        rows = lambda: b.js("Array.from(document.querySelectorAll('.diffnote-diff tr[data-diffnote-new]')).map(function(r){return +r.getAttribute('data-diffnote-new')})")
        marker = lambda n: f"Array.from(document.querySelectorAll('.diffnote-expand-row')).filter(function(r){{return r.textContent.includes('{n}')}})[0]"
        before = len(rows())
        b.js(marker(53) + ".querySelector('[data-diffnote-expand=top]').click()")
        self.assertTrue(b.wait(f"document.querySelectorAll('.diffnote-diff tr[data-diffnote-new]').length === {before + 20}"))
        self.assertTrue(self.same_page())
        # The rest of that place at once.
        b.js(marker(33) + ".querySelector('[data-diffnote-expand=all]').click()")
        self.assertTrue(b.wait(f"document.querySelectorAll('.diffnote-diff tr[data-diffnote-new]').length === {before + 53}"))
        got = rows()
        self.assertEqual(got[got.index(23):got.index(77)], list(range(23, 77)))
        self.assertIn("row 50", b.text("table.diffnote-diff"))
        # Looking records nothing.
        self.assertEqual(entries(self.review), 3)

    def test_a_file_that_was_only_moved_is_one_place_the_server_fills_in(self):
        # Its diff is empty, so the whole file is the place to open, and the
        # served page has no lines of it until it asks for them.
        repo = os.path.join(self.fresh("moved"), "repo")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        harness.write(repo, "src/stays.py", "".join("row %d\n" % n for n in range(1, 31)))
        harness.write(repo, "touched.py", "x = 1\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1")
        harness.git(repo, "tag", "c1")
        os.makedirs(os.path.join(repo, "src", "deeper"))
        harness.git(repo, "mv", "src/stays.py", "src/deeper/stays.py")
        harness.write(repo, "touched.py", "x = 2\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c2")
        harness.git(repo, "tag", "c2")
        review = os.path.join(self.fresh("moved-review"), "moved.diffnote")
        harness.review_of(repo, review, "c2", base="c1", comments=[
            {"file": "touched.py", "line": "x = 2", "body": "ここだけ変更。"},
        ])
        self.serve(review)
        b = self.b
        moved = f"{CUR} section.diffnote-file[data-diffnote-file='src/deeper/stays.py']"
        b.js("var d = document.querySelector(%s); d.open = true; d.dispatchEvent(new Event('toggle'))"
             % json.dumps(moved + " details"))
        self.assertTrue(b.wait_exists(moved + " [data-diffnote-expand='all']"))
        self.assertEqual(b.count(moved + " tr[data-diffnote-new]"), 0, "nothing of it is in the page yet")
        b.click(moved + " [data-diffnote-expand='all']")
        self.assertTrue(b.wait("document.querySelectorAll(%s).length === 30" % json.dumps(moved + " tr[data-diffnote-new]")))
        self.assertIn("row 30", b.text(moved + " table"))
        self.assertEqual(entries(self.review), 3, "looking records nothing")

    def test_a_comment_can_be_written_on_a_line_that_was_left_out_and_shown(self):
        self.serve(self.gaps)
        b = self.b
        b.js("Array.from(document.querySelectorAll('.diffnote-expand-row')).filter(function(r){return r.textContent.includes('53')})[0].querySelector('[data-diffnote-expand=all]').click()")
        self.assertTrue(b.wait("document.querySelectorAll('.diffnote-diff tr[data-diffnote-new=\"50\"]').length === 1"))
        b.choose(f"{CUR} table[data-diffnote-file='long.txt'] tr[data-diffnote-new='50'] .diffnote-line__gutter-new")
        self.assertTrue(b.wait_exists(".diffnote-composer-row"))
        self.assertEqual(b.text(".diffnote-compose__where"), "long.txt:50")
        self.write(".diffnote-composer-row textarea", "ここも気になります")
        b.js("document.querySelector('.diffnote-composer-row .diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait("!document.querySelector('.diffnote-composer-row')"))
        self.assertIn("long.txt:50", recorded(self.review))
        # The thread brought its own context in; what was shown stays shown.
        self.assertTrue(b.wait_exists(f"{CUR} table[data-diffnote-file='long.txt'] .diffnote-thread-row"))
        self.assertTrue(b.exists("tr[data-diffnote-new='30']"))
        self.assertTrue(b.exists("tr[data-diffnote-new='70']"))


def git_short(repo, rev):
    return harness.git(repo, "rev-parse", "--short=7", rev)


class ServeAddsTheLatestDiff(ServedCase):
    """A commit made while `diffnote review` runs is told on the page and taken in by
    its button. (What is recorded, and when, is in `tests/cli.rs`.)"""

    def open_page(self, server):
        self.server = server
        self.addCleanup(server.stop)
        self.b = self.browser
        ready = "!!document.querySelector('.diffnote-file')"
        self.b.open(server.url, ready=ready)

    def test_the_pull_button_takes_in_a_commit_made_after_the_server_started(self):
        repo = make_gaps_review(self.root, name="pulled")[1]
        review = os.path.join(self.fresh("review"), "pulled.diffnote")
        self.open_page(Served(review, cwd=repo, extra=["--base", "c1"]))
        b = self.b
        self.assertEqual(b.js("document.querySelectorAll('[data-diffnote-revision-link]').length"), 1, "one revision: its tab is shown")
        harness.write(repo, "long.txt", "".join(f"new {n}\n" for n in range(1, 101)))
        harness.git(repo, "commit", "-q", "-am", "c3")
        before = entries(review)
        self.assertFalse(b.exists("[data-diffnote-notice='pending']"), "nothing new yet")
        b.js("window.dispatchEvent(new Event('focus'))")
        self.assertTrue(b.wait_exists("[data-diffnote-notice='pending']"), "the new commit is told")
        self.assertEqual(entries(review), before, "telling doesn't take it in")
        # Pressing the notice opens the settings screen at 全般, where the
        # button (moved out of the topbar) now lives.
        b.click("[data-diffnote-notice='pending']")
        self.assertTrue(b.wait_exists("[data-diffnote-pull]"))
        self.assertEqual(self.settings_section(), "general")
        b.click("[data-diffnote-pull]")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-revision-link]').length === 2"))
        self.assertIn("差分を記録しました", b.js("document.querySelector('[data-diffnote-pull-note]').textContent"))
        labels = b.js("[...document.querySelectorAll('[data-diffnote-revision-link]')].map(a => a.textContent).join('|')")
        self.assertRegex(labels, r"^#1 [0-9a-f]{7} \(\d+/\d\d \d\d:\d\d\)\|#2 [0-9a-f]{7} \(\d+/\d\d \d\d:\d\d\)$",
                         "the revisions are named by their commits, not the base")
        # (With a revision before it, the base is a menu whose first choice is the base;
        # this is part of the topbar, so it is visible with the settings screen open too.)
        self.assertTrue(b.js("document.querySelector('[data-diffnote-base]').textContent.startsWith('ベース: ')"))
        base = b.js("document.querySelector('[data-diffnote-base-select] option').textContent")
        self.assertEqual(base, git_short(repo, "c1"))
        self.assertGreater(entries(review), before)
        self.assertEqual(b.js("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink"), "1",
                         "what was taken in is shown")
        self.assertFalse(b.exists("[data-diffnote-notice='pending']"), "no longer new")
        b.click("[data-diffnote-pull]")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-pull-note]').textContent.includes('新しい変更はありません')"))
        self.assertEqual(b.js("document.querySelectorAll('[data-diffnote-revision-link]').length"), 2)


class Reopen(ServedCase):
    """`diffnote open`: the last saved revision only, with no pull button and
    a later commit changing nothing it shows."""

    def start_reopened(self, repo, review):
        self.repo = repo
        self.review = review
        self.server = Served(review, cwd=repo, command="open", author="検証者")
        self.addCleanup(self.server.stop)
        self.b = self.browser
        ready = "!!document.querySelector('.diffnote-file')"
        self.b.open(self.server.url, ready=ready)

    def test_nothing_is_added_at_start_and_no_pull_button_is_offered(self):
        repo = harness.make_gaps_review(self.root, name="reopen1")[1]
        review = os.path.join(self.fresh("review"), "reopen1.diffnote")
        harness.review_of(repo, review, "c2", base="c1", comments=[
            {"file": "long.txt", "line": "TWENTY", "body": "20 行目を変えました。"},
        ])
        before = entries(review)
        # A further commit, made after the review: `open` never looks at it.
        harness.write(repo, "long.txt", "x\n")
        harness.git(repo, "commit", "-q", "-am", "c3")
        self.start_reopened(repo, review)
        b = self.b
        self.assertEqual(entries(review), before, "nothing recorded at startup")
        self.assertEqual(b.js("document.querySelectorAll('[data-diffnote-revision-link]').length"), 1)
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        self.assertFalse(b.exists("[data-diffnote-pull]"), "no way to pull, even on 全般: reopen adds nothing, ever")
        b.click("[data-diffnote-screen-back]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))
        b.js("window.dispatchEvent(new Event('focus'))")
        b.settle()
        self.assertFalse(b.exists("[data-diffnote-notice='pending']"), "not even told about it")

class BrowserHistory(ServedCase):
    """The browser's own back/forward buttons retrace revision switches,
    settings screens, and jumps (deep links).

    The page settles before every `history.back()`/`forward()` and
    `b.escape()` here: the listener that hears them is attached by a
    `useEffect`, which runs a frame after the element it belongs to first
    appears (`wait_exists` only says the element is there). Firing the key
    or navigating sooner sometimes beats the listener to it."""

    def settle(self):
        self.b.settle()

    def current_tab(self):
        return self.b.js("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink")

    def test_back_and_forward_retrace_revision_switches(self):
        self.serve()
        b = self.b
        first = self.current_tab()
        self.settle()
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === '0'"))
        self.settle()
        b.js("history.back()")
        self.assertTrue(b.wait(f"document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === {json.dumps(first)}"))
        self.settle()
        b.js("history.forward()")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === '0'"))

    def test_back_and_forward_retrace_opening_and_closing_the_settings_screens(self):
        self.serve()
        b = self.b
        self.assertFalse(b.exists("[data-diffnote-screen]"))
        self.settle()
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen]"))
        self.assertEqual(self.settings_section(), "general")
        self.settle()
        b.click("[data-diffnote-user-settings]")
        self.assertTrue(b.wait("(function(){var p=document.querySelector('[data-diffnote-screen]'); return p && p.dataset.diffnoteScreenSection === 'user'})()"))
        self.settle()
        b.js("history.back()")
        self.assertTrue(b.wait("(function(){var p=document.querySelector('[data-diffnote-screen]'); return p && p.dataset.diffnoteScreenSection === 'general'})()"))
        self.settle()
        b.js("history.back()")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-screen]')"))
        self.settle()
        b.js("history.forward()")
        self.assertTrue(b.wait("(function(){var p=document.querySelector('[data-diffnote-screen]'); return p && p.dataset.diffnoteScreenSection === 'general'})()"))
        self.settle()
        b.js("history.forward()")
        self.assertTrue(b.wait("(function(){var p=document.querySelector('[data-diffnote-screen]'); return p && p.dataset.diffnoteScreenSection === 'user'})()"))

    def test_back_and_forward_retrace_a_thread_jump_from_the_sidebar(self):
        self.serve()
        b = self.b
        original = self.current_tab()
        thread_id = b.js("document.querySelector('[data-diffnote-jump]').getAttribute('data-diffnote-jump')")
        hover = "document.querySelector(%s).classList.contains('diffnote-hover')" % json.dumps(f'[data-diffnote-thread-id="{thread_id}"]')
        self.settle()
        b.click(f"[data-diffnote-jump='{thread_id}']")
        self.assertTrue(b.wait(hover))
        # Elsewhere first, so back has something distinct to undo.
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === '0'"))
        self.settle()
        b.js("history.back()")
        self.assertTrue(b.wait(f"document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === {json.dumps(original)}"))
        self.assertTrue(b.wait(hover), "the jump (and its highlight) come back too")

    def test_a_link_whose_target_is_a_place_goes_there(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        box = f"#{card} .diffnote-reply textarea"
        self.write(box, "[割り算のところ](calc.py:14@1) と [ほか](javascript:alert(1))")
        b.js(f"document.querySelector({json.dumps(box)}).form.requestSubmit()")
        link = f"#{card} [data-diffnote-lineref]"
        self.assertTrue(b.wait_exists(link))
        self.assertEqual(b.text(link), "割り算のところ", "its own words, not the place")
        # Not a place, not an address: only the words.
        self.assertEqual(b.count(f"#{card} a[href^='javascript']"), 0)
        b.click(link)
        self.assertTrue(b.wait("decodeURIComponent(location.hash).includes('rev=1') && decodeURIComponent(location.hash).includes('at=lines:calc.py:R14')"), b.js("location.hash"))
        self.assertTrue(b.wait("!!document.querySelector('tr.diffnote-linked')"))

    def test_back_and_forward_retrace_a_line_reference_clicked_in_a_comment(self):
        self.serve()
        b = self.b
        card = self.card("mul の型")
        self.reply_to(card, "calc.py:14 を見てください")
        self.settle()
        b.click("[data-diffnote-revision-link='0']")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === '0'"))
        b.click("[data-diffnote-revision-link='1']")
        self.assertTrue(b.wait_exists("[data-diffnote-lineref]"))
        b.click("[data-diffnote-lineref]")
        self.assertTrue(b.wait("!!document.querySelector('tr.diffnote-linked')"))
        # One step back: the jump itself is undone (the revision switch is a
        # step of its own, from before it).
        self.settle()
        b.js("history.back()")
        self.assertTrue(b.wait("!document.querySelector('tr.diffnote-linked')"))
        self.assertEqual(b.js("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink"), "1")
        self.settle()
        b.js("history.back()")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === '0'"))
        # Forward, twice: the switch, then the jump, both come back.
        self.settle()
        b.js("history.forward()")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === '1'"))
        self.settle()
        b.js("history.forward()")
        self.assertTrue(b.wait("!!document.querySelector('tr.diffnote-linked')"), "the jump is retraced too")

    def test_opening_a_url_with_a_hash_starts_there_directly(self):
        self.serve()
        b = self.b
        url = self.server.url.split('#')[0] + '#rev=1'
        b.open(url, ready="!!document.querySelector('.diffnote-file')")
        self.assertTrue(b.wait("document.querySelector('[data-diffnote-revision-link].is-current').dataset.diffnoteRevisionLink === '0'"))


if __name__ == "__main__":
    unittest.main()


class FirstScreen(ServedCase):
    """`diffnote review` with nothing said and no review: the page is the
    first screen, which makes the review from what is chosen on it. (What
    it offers and what it makes is in `tests/cli.rs`; here, that the page
    shows it and sends it.)"""

    def start(self, cwd, name):
        self.review = os.path.join(cwd, name + ".diffnote")
        self.server = Served(self.review, cwd=cwd, author="検証者")
        self.addCleanup(self.server.stop)
        b = self.b = self.browser
        b.open(self.server.url, ready="!!document.querySelector('[data-diffnote-setup]')")
        return b

    def create(self):
        """Presses 「レビューを作る」 and waits for the page to come back as the review."""
        b = self.b
        b.js("window.__marker='first-screen'")
        b.click("[data-diffnote-setup-create]")
        self.assertTrue(b.wait("!window.__marker && document.readyState==='complete' && !!document.querySelector('[data-diffnote-revision-link]')", timeout=15))
        self.assertFalse(b.exists("[data-diffnote-setup]"))

    def says(self, where, text):
        """Waits for what a repository's range takes in to say `text` (an
        answer still on its way, or an earlier one still shown, is waited
        out)."""
        b = self.b
        sel = json.dumps(where)
        self.assertTrue(b.wait("(function(e){ return !!e && e.textContent.includes(%s); })(document.querySelector(%s))" % (json.dumps(text), sel)),
                        b.js("(function(e){return e && e.textContent})(document.querySelector(%s))" % sel))

    def test_in_a_repository_its_range_is_chosen_from_the_form_or_the_graph_and_the_review_is_made(self):
        repo = harness.make_gaps_review(self.root, name="first-git")[1]
        b = self.start(repo, "first")
        self.assertFalse(os.path.exists(self.review), "nothing until it is answered")
        # What it is of: said in a line, the choices only when asked for.
        self.assertIn("このリポジトリのコミット", b.text("[data-diffnote-setup-kind-line]"))
        self.assertFalse(b.exists("[data-diffnote-setup-kind]"))
        b.click("[data-diffnote-setup-kind-change]")
        self.assertTrue(b.wait_exists("[data-diffnote-setup-kind=git]"))
        self.assertTrue(b.js("document.querySelector('[data-diffnote-setup-kind=git]').checked"))
        self.assertTrue(b.js("document.querySelector('[data-diffnote-setup-kind=workspace]').disabled"), "no repositories under a repository")
        self.assertFalse(b.js("document.querySelector('[data-diffnote-setup-kind=raw]').disabled"))
        # On main at its tip: reviewed from the commit before HEAD, so that
        # there is something to review.
        c1 = harness.git(repo, "rev-parse", "--short=7", "c1")
        self.assertEqual(b.value("[data-diffnote-setup-from]"), c1)
        self.assertIn("直前のコミット", b.text("[data-diffnote-setup-range]"))
        self.says("[data-diffnote-setup-said]", "1 コミット")
        self.assertEqual(b.value("[data-diffnote-setup-to]"), "HEAD")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-setup-to]').disabled"), "a review of one goes to HEAD, each time")
        self.assertFalse(b.js("document.querySelector('[data-diffnote-setup-create]').disabled"))
        self.assertIn("1 コミット", b.text("[data-diffnote-setup-totals]"))
        # Typed in: a mistake is said, and nothing can be made until it is put right.
        b.set_value("[data-diffnote-setup-from]", "nope")
        self.says("[data-diffnote-setup-said]", "nope")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-setup-create]').disabled"))
        # The graph: HEAD and its branch named, and a commit chosen as where
        # it compares from: that commit's snapshot.
        graph = "[data-diffnote-graph='']"
        self.assertTrue(b.wait_exists(f"{graph} [data-diffnote-graph-ref='HEAD']"))
        head = harness.git(repo, "rev-parse", "HEAD")
        first = harness.git(repo, "rev-parse", "c1")
        b.click(f"{graph} [data-diffnote-graph-commit='{first}'] [data-diffnote-graph-from]")
        self.assertEqual(b.value("[data-diffnote-setup-from]"), first[:12])
        self.says("[data-diffnote-setup-said]", "1 コミット")
        self.assertTrue(b.wait_exists(f"{graph} [data-diffnote-graph-commit='{first}'] [data-diffnote-graph-from-mark]"), "where it compares from")
        self.assertTrue(b.exists(f"{graph} [data-diffnote-graph-commit='{head}'] [data-diffnote-graph-to-mark]"), "and up to")
        self.assertTrue(b.exists(f"{graph} [data-diffnote-graph-commit='{head}'][data-diffnote-graph-in]"), "what came after it is marked")
        self.assertFalse(b.exists(f"{graph} [data-diffnote-graph-commit='{first}'][data-diffnote-graph-in]"))
        self.assertFalse(b.exists(f"{graph} [data-diffnote-graph-to]"), "where it ends is not chosen here")
        b.set_value("[data-diffnote-setup-title]", "最初の画面から")
        b.click("[data-diffnote-setup-more] summary")
        b.click("[data-diffnote-setup-snapshot=full]")
        self.create()
        self.assertTrue(os.path.exists(self.review))
        self.assertEqual(b.count("[data-diffnote-revision-link]"), 1)
        self.assertEqual(b.text(".diffnote-title"), "最初の画面から")
        self.assertEqual(b.text("[data-diffnote-base] code"), c1)
        self.assertEqual(json.loads(harness.member(self.review, "settings.json"))["title"], "最初の画面から")
        self.assertIn('"snapshot_mode":"full"', harness.member(self.review, "review.jsonl"))

    def test_the_page_is_shown_first_saying_it_is_reading_and_the_screen_comes_when_it_has(self):
        repo = harness.make_gaps_review(self.root, name="first-slow")[1]
        self.review = os.path.join(repo, "slow.diffnote")
        self.server = Served(self.review, cwd=repo, author="検証者")
        self.addCleanup(self.server.stop)
        b = self.b = self.browser
        # What the screen is drawn from is held back, as a large directory would.
        b.cdp.call("Fetch.enable", patterns=[{"urlPattern": "*/api/setup"}])
        self.addCleanup(lambda: b.cdp.call("Fetch.disable"))
        b.open(self.server.url, ready="!!document.querySelector('[data-diffnote-setup-loading]')")
        self.assertIn("リポジトリを調べています", b.text("[data-diffnote-setup-loading]"))
        self.assertFalse(b.exists("[data-diffnote-setup]"))
        held = b.cdp.event("Fetch.requestPaused")
        b.cdp.call("Fetch.continueRequest", requestId=held["params"]["requestId"])
        self.assertTrue(b.wait("!!document.querySelector('[data-diffnote-setup-kind-line]')"))
        self.assertFalse(b.exists("[data-diffnote-setup-loading]"))

    def test_where_it_ends_is_chosen_from_a_list_even_for_a_commit_with_no_name(self):
        project = os.path.join(self.root, "first-ends")
        repo = os.path.join(project, "x")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        for n in (1, 2, 3):
            harness.write(repo, "a.txt", "%d\n" % n)
            harness.git(repo, "add", "-A")
            harness.git(repo, "commit", "-q", "-m", "c%d" % n)
        b = self.start(project, "first")
        middle = harness.git(repo, "rev-parse", "HEAD~1")
        graph = "[data-diffnote-graph='x']"
        self.assertTrue(b.wait_exists(f"{graph} [data-diffnote-graph-commit='{middle}']"))
        b.click(f"{graph} [data-diffnote-graph-commit='{middle}'] [data-diffnote-graph-to]")
        self.assertTrue(b.wait_exists("[data-diffnote-graph-names]"), "a list, though there is one thing in it")
        self.assertFalse(b.exists("[data-diffnote-graph-to-name]"))
        self.assertEqual(b.value("[data-diffnote-setup-repo='x'] [data-diffnote-setup-to]"), "HEAD", "nothing chosen yet")
        b.click("[data-diffnote-graph-to-commit]")
        self.assertEqual(b.value("[data-diffnote-setup-repo='x'] [data-diffnote-setup-to]"), middle[:12])

    def test_where_it_ends_off_head_has_its_history_shown_too(self):
        # A workspace of one repository whose history is a year old: main,
        # `side` from main's 5th, and HEAD on `feature` from main's tip.
        project = os.path.join(self.root, "first-ends")
        repo = os.path.join(project, "app")
        os.makedirs(repo)
        git(repo, "init", "-q", "-b", "main")
        old = "2025-01-01T00:00:00"
        saved = {k: os.environ.get(k) for k in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE")}
        os.environ["GIT_AUTHOR_DATE"] = os.environ["GIT_COMMITTER_DATE"] = old
        try:
            for n in range(40):
                write(repo, "a.txt", f"main {n}\n")
                git(repo, "add", "-A")
                git(repo, "commit", "-q", "-m", f"main {n}")
            git(repo, "checkout", "-q", "-b", "side", "HEAD~35")
            write(repo, "b.txt", "side\n")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "side")
            git(repo, "checkout", "-q", "-b", "feature", "main")
            write(repo, "a.txt", "feature\n")
            git(repo, "commit", "-q", "-am", "feature")
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        os.makedirs(os.path.join(project, "other"))
        b = self.start(project, "first")
        side = harness.git(repo, "rev-parse", "side")
        graph = "[data-diffnote-graph='app']"
        self.assertTrue(b.wait_exists(f"{graph} [data-diffnote-graph-commit]"))
        self.assertFalse(b.exists(f"{graph} [data-diffnote-graph-commit='{side}']"), "off HEAD's line, and old")
        b.set_value("[data-diffnote-setup-repo='app'] [data-diffnote-setup-to]", "side")
        self.assertTrue(b.wait_exists(f"{graph} [data-diffnote-graph-commit='{side}']"), "where it ends, with its history")
        fork = harness.git(repo, "rev-parse", "side~1")
        self.assertTrue(b.exists(f"{graph} [data-diffnote-graph-commit='{fork}']"))

    def test_in_a_project_of_repositories_each_is_a_line_and_the_one_chosen_has_its_range_and_graph(self):
        project = project_of_repos(self.root, "first-ws")
        b = self.start(project, "first")
        self.assertIn("複数のリポジトリ", b.text("[data-diffnote-setup-kind-line]"))
        repos = b.js("[...document.querySelectorAll('[data-diffnote-setup-repo]')].map(function (d) { return d.dataset.diffnoteSetupRepo; })")
        self.assertEqual(repos, ["backend/repo-a", "mobile-app"])
        row = lambda path: f"[data-diffnote-setup-repo='{path}']"
        # Each says what it would review, before it is ticked; none is in yet.
        self.says(f"{row('backend/repo-a')} [data-diffnote-setup-summary]", "1 コミット・1 ファイル")
        self.says(f"{row('mobile-app')} [data-diffnote-setup-summary]", "1 コミット・2 ファイル")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-setup-create]').disabled"))
        # The first is the one chosen: its range open, its history beside.
        self.assertTrue(b.exists(f"{row('backend/repo-a')} [data-diffnote-setup-range]"))
        self.assertFalse(b.exists(f"{row('mobile-app')} [data-diffnote-setup-range]"))
        self.assertTrue(b.wait_exists("[data-diffnote-graph='backend/repo-a'] [data-diffnote-graph-commit]"))
        b.click(f"{row('backend/repo-a')} [data-diffnote-setup-include]")
        self.assertTrue(b.wait("!document.querySelector('[data-diffnote-setup-create]').disabled"))
        self.assertIn("1 リポジトリ・1 コミット・1 ファイル", b.text("[data-diffnote-setup-totals]"))
        # Where it ends: HEAD unless named; named, it is looked up.
        to = f"{row('backend/repo-a')} [data-diffnote-setup-to]"
        b.set_value(to, "nowhere")
        self.says(f"{row('backend/repo-a')} [data-diffnote-setup-said]", "nowhere")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-setup-create]').disabled"))
        b.set_value(to, "feature")
        self.says(f"{row('backend/repo-a')} [data-diffnote-setup-said]", "1 コミット")
        # For all at once: the last commits (two is more than repo-a has).
        b.click("[data-diffnote-setup-bulk-mode=last]")
        b.set_value("[data-diffnote-setup-bulk-count]", "2")
        self.says(f"{row('backend/repo-a')} [data-diffnote-setup-said]", "feature~2")
        self.assertTrue(b.js("document.querySelector('[data-diffnote-setup-create]').disabled"))
        b.set_value("[data-diffnote-setup-bulk-count]", "1")
        self.says(f"{row('backend/repo-a')} [data-diffnote-setup-said]", "1 コミット")
        b.click("[data-diffnote-setup-bulk-mode=suggested]")
        # From the graph: chosen for this one alone, and back to all's.
        c2 = harness.git(os.path.join(project, "backend/repo-a"), "rev-parse", "feature")
        graph = "[data-diffnote-graph='backend/repo-a']"
        b.click(f"{graph} [data-diffnote-graph-commit='{c2}'] [data-diffnote-graph-from]")
        self.assertTrue(b.wait_exists(f"{row('backend/repo-a')} [data-diffnote-setup-custom]"))
        # Where it ends, from the graph: a commit with names asks which --
        # a name, which moves on with what is done after, or the commit.
        b.click(f"{graph} [data-diffnote-graph-commit='{c2}'] [data-diffnote-graph-to]")
        self.assertTrue(b.wait_exists("[data-diffnote-graph-names]"))
        self.assertEqual(b.js("[...document.querySelectorAll('[data-diffnote-graph-to-name]')].map(e => e.dataset.diffnoteGraphToName)"), ["HEAD", "feature"])
        b.click("[data-diffnote-graph-to-commit]")
        self.assertEqual(b.value(to), c2[:12])
        b.click(f"{graph} [data-diffnote-graph-commit='{c2}'] [data-diffnote-graph-to]")
        self.assertTrue(b.wait_exists("[data-diffnote-graph-to-name='feature']"))
        b.click("[data-diffnote-graph-to-name='feature']")
        self.assertEqual(b.value(to), "feature")
        self.assertFalse(b.exists("[data-diffnote-graph-names]"), "the choice goes once made")
        # The field offers the names the graph has.
        self.assertEqual(b.js("[...document.querySelectorAll('#' + document.querySelector(%s).getAttribute('list') + ' option')].map(o => o.value)" % json.dumps(to)), ["HEAD", "feature", "main"])
        b.click(f"{row('backend/repo-a')} [data-diffnote-setup-uncustom]")
        self.assertTrue(b.wait(f"!document.querySelector({json.dumps(row('backend/repo-a') + ' [data-diffnote-setup-custom]')})"))
        # Another chosen: its range and its history.
        b.click(f"{row('mobile-app')} .diffnote-setup__repo-name")
        self.assertTrue(b.wait_exists(f"{row('mobile-app')} [data-diffnote-setup-range]"))
        self.assertTrue(b.wait_exists("[data-diffnote-graph='mobile-app'] [data-diffnote-graph-commit]"))
        self.assertFalse(b.exists(f"{row('backend/repo-a')} [data-diffnote-setup-range]"))
        # A path that is no repository is refused where it is typed.
        b.set_value("[data-diffnote-setup-add-path]", "docs")
        b.click("[data-diffnote-setup-add]")
        self.assertTrue(b.wait_exists("[data-diffnote-setup-add-error]"))
        # The review is of repo-a alone, up to `feature` (by its name).
        self.create()
        files = b.js("[...document.querySelectorAll('%s section.diffnote-file')].map(function (s) { return s.dataset.diffnoteFile; })" % CUR)
        self.assertEqual(files, ["backend/repo-a/a.txt"])
        self.assertIn("1 リポジトリ", b.text("[data-diffnote-base]"))
        self.assertIn('"target":"feature"', harness.member(self.review, "review.jsonl"))


class Repositories(ServedCase):
    """リポジトリ on the settings screen of a review of several: the ones it
    is of, one taken out, one added. (What that does to the next revision
    is in `tests/cli.rs`.)"""

    def test_a_repository_is_taken_out_and_one_added_from_the_screen(self):
        project = project_of_repos(self.root, "repos")
        self.review = os.path.join(project, "r.diffnote")
        self.server = Served(self.review, cwd=project, author="検証者", extra=["--type", "workspace"])
        self.addCleanup(self.server.stop)
        b = self.b = self.browser
        b.open(self.server.url, ready="!!document.querySelector('.diffnote-file')")
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen-nav=repos]"))
        b.click("[data-diffnote-screen-nav=repos]")
        self.assertTrue(b.wait_exists("[data-diffnote-repos-pane]"))
        rows = lambda: b.js("[...document.querySelectorAll('[data-diffnote-repo]')].map(function (li) { return li.dataset.diffnoteRepo; })")
        self.assertEqual(rows(), ["backend/repo-a", "mobile-app"])
        self.assertFalse(b.exists("[data-diffnote-repo-away]"), "both are here")
        # What one is compared up to is changed in its row.
        self.assertEqual(b.js("document.querySelector(\"[data-diffnote-repo='backend/repo-a'] [data-diffnote-repo-target]\").dataset.diffnoteRepoTarget"), "HEAD")
        b.click("[data-diffnote-repo='backend/repo-a'] [data-diffnote-repo-target-change]")
        self.assertTrue(b.wait_exists("[data-diffnote-repo='backend/repo-a'] [data-diffnote-repo-target-rev]"))
        b.set_value("[data-diffnote-repo='backend/repo-a'] [data-diffnote-repo-target-rev]", "main")
        b.click("[data-diffnote-repo='backend/repo-a'] [data-diffnote-repo-target-save]")
        self.assertTrue(b.wait("document.querySelector(\"[data-diffnote-repo='backend/repo-a'] [data-diffnote-repo-target]\") && document.querySelector(\"[data-diffnote-repo='backend/repo-a'] [data-diffnote-repo-target]\").dataset.diffnoteRepoTarget === 'main'"))
        self.assertEqual(json.loads(harness.member(self.review, "settings.json"))["repos"][0]["target"], "main")
        # Taken out, after being asked once more.
        b.click("[data-diffnote-repo='mobile-app'] [data-diffnote-repo-remove]")
        self.assertTrue(b.wait_exists("[data-diffnote-repo='mobile-app'] [data-diffnote-repo-remove-confirm]"))
        self.assertEqual(rows(), ["backend/repo-a", "mobile-app"], "not yet")
        b.click("[data-diffnote-repo='mobile-app'] [data-diffnote-repo-remove-confirm]")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-repo]').length === 1"))
        self.assertEqual(rows(), ["backend/repo-a"])
        self.assertTrue(b.js("document.querySelector('[data-diffnote-repo-remove]').disabled"), "the last one stays")
        self.assertIn("1 リポジトリ", b.text("[data-diffnote-base]"))
        # It is now offered again, being under the directory; added from
        # a commit chosen as on the first screen.
        self.assertTrue(b.wait_exists("[data-diffnote-repo-pick='mobile-app']"))
        b.click("[data-diffnote-repo-pick='mobile-app']")
        self.assertTrue(b.wait_exists("[data-diffnote-repo-adding='mobile-app']"))
        self.assertIn("2 ファイル", b.text("[data-diffnote-repo-adding='mobile-app'] input:checked + span"))
        self.assertTrue(b.wait("document.querySelector(\"[data-diffnote-repo-adding='mobile-app'] [data-diffnote-setup-target-preview]\").textContent.includes('1 コミット')"))
        b.click("[data-diffnote-repo-add]")
        self.assertTrue(b.wait("document.querySelectorAll('[data-diffnote-repo]').length === 2"))
        self.assertEqual(rows(), ["backend/repo-a", "mobile-app"])
        self.assertFalse(b.exists("[data-diffnote-repo-adding]"))
        self.assertIn("2 リポジトリ", b.text("[data-diffnote-base]"))
        # A path that is no repository is refused where it was typed.
        b.set_value("[data-diffnote-repo-path]", "docs")
        b.click("[data-diffnote-repo-look]")
        self.assertTrue(b.wait_exists("[data-diffnote-repo-add-error]"))
        settings = json.loads(harness.member(self.review, "settings.json"))
        self.assertEqual([r["path"] for r in settings["repos"]], ["backend/repo-a", "mobile-app"])

    def test_a_review_of_one_repository_has_no_such_screen(self):
        self.serve()
        b = self.b
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen-nav=settings]"))
        self.assertFalse(b.exists("[data-diffnote-screen-nav=repos]"))


class NewSideOnly(ServedCase):
    """「新しい側のみ」: the file as it is now, with what was added marked and
    what was taken out folded to a line that keeps the threads on it."""

    def test_removed_lines_fold_to_a_line_and_their_threads_stay(self):
        repo = os.path.join(self.root, "newside")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        harness.write(repo, "a.txt", "one\ntwo\nthree\nfour\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1")
        harness.git(repo, "tag", "c1")
        harness.write(repo, "a.txt", "one\nthree\nfour\nfive\n")
        harness.git(repo, "commit", "-q", "-am", "c2")
        harness.git(repo, "tag", "c2")
        master = os.path.join(self.root, "newside.diffnote")
        harness.review_of(repo, master, "c2", base="c1", comments=[
            {"file": "a.txt", "line": "five", "body": "five を足した"},
        ])
        self.serve(master)
        b = self.b
        table = f"{CUR} table[data-diffnote-file='a.txt']"
        # A thread on the removed line (taken out, nothing in its place),
        # written where the old side can be pressed.
        b.choose(f"{table} tr[data-diffnote-old='2'] .diffnote-line__gutter-old")
        self.write(".diffnote-compose textarea", "消した two について")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait_count(f"{table} .diffnote-thread", 2))
        b.click("[data-diffnote-view-menu]")
        self.assertEqual(b.text(".diffnote-layout__button[data-diffnote-layout=new]"), "新しい側のみ")
        b.click("[data-diffnote-layout=new]")
        self.assertTrue(b.wait_exists(f"{table}.diffnote-diff--new"))
        # No removed rows, no old numbers; the run of two folds to one line.
        self.assertEqual(b.count(f"{table} tr.diffnote-line--removed"), 0)
        self.assertEqual(b.js(f"getComputedStyle(document.querySelector(\"{table} .diffnote-line__gutter-new\").previousElementSibling).display"), "none")
        runs = b.js(f"[...document.querySelectorAll(\"{table} tr.diffnote-removed-run\")].map(function (r) {{ return r.dataset.diffnoteRemoved + ':' + r.textContent.trim(); }})")
        self.assertEqual(runs, ["1:1 行を削除"])
        self.assertEqual(b.js(f"[...document.querySelectorAll(\"{table} tr[data-diffnote-new]\")].map(function (r) {{ return r.dataset.diffnoteNew + (r.classList.contains('diffnote-line--added') ? '+' : ''); }})"),
                         ["1", "2", "3", "4+"])
        # Both threads are still there: the one on the removed line under the fold.
        self.assertEqual(b.count(f"{table} .diffnote-thread"), 2)
        self.assertEqual(b.js(f"document.querySelector(\"{table} tr.diffnote-removed-run\").nextElementSibling.className"), "diffnote-thread-row")
        # A comment on a new line is written as ever.
        b.choose(f"{table} tr[data-diffnote-new='4'] .diffnote-line__gutter-new")
        self.assertEqual(b.text(".diffnote-compose__where"), "a.txt:4")
        self.write(".diffnote-compose textarea", "five も")
        b.js("document.querySelector('.diffnote-compose').requestSubmit()")
        self.assertTrue(b.wait_count(f"{table} .diffnote-thread", 3))
        self.assertIn("a.txt:4", recorded(self.review))
        # Kept, as the other layouts are.
        self.assertEqual(self.server.api("/api/model")["model"]["user_settings"]["view"]["layout"], "new")


class Pictures(ServedCase):
    """A changed picture is shown as what it was and what it is, side by
    side; one that came is shown alone."""

    def test_a_changed_picture_is_shown_as_both_its_versions(self):
        repo = os.path.join(self.root, "pictures")
        os.makedirs(repo)
        harness.git(repo, "init", "-q", "-b", "main")
        with open(os.path.join(repo, "logo.png"), "wb") as f:
            f.write(harness.png(4, 3, (200, 30, 30)))
        harness.write(repo, "a.txt", "one\n")
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c1")
        harness.git(repo, "tag", "c1")
        with open(os.path.join(repo, "logo.png"), "wb") as f:
            f.write(harness.png(6, 2, (30, 30, 200)))
        with open(os.path.join(repo, "new.png"), "wb") as f:
            f.write(harness.png(2, 2, (30, 200, 30)))
        with open(os.path.join(repo, "app.ico"), "wb") as f:
            f.write(harness.ico(harness.png(16, 16, (200, 200, 30)), 16))
        harness.git(repo, "add", "-A")
        harness.git(repo, "commit", "-q", "-m", "c2")
        harness.git(repo, "tag", "c2")
        master = os.path.join(self.root, "pictures.diffnote")
        harness.review_of(repo, master, "c2", base="c1")
        # (No text in the diff: nothing for `serve` to wait for but the files.)
        self.review = os.path.join(self.fresh("review"), "r.diffnote")
        shutil.copy(master, self.review)
        self.server = Served(self.review, author="検証者")
        self.addCleanup(self.server.stop)
        b = self.b = self.browser
        b.open(self.server.url, ready="!!document.querySelector('.diffnote-file')")
        b.click(f"{CUR} [data-diffnote-open-all]")
        logo = f"{CUR} section.diffnote-file[data-diffnote-file='logo.png']"
        self.assertTrue(b.wait_exists(f"{logo} [data-diffnote-image-diff]"))
        self.assertFalse(b.exists(f"{logo} [data-diffnote-binary]"), "not just 'binary'")
        # Both versions, from the server, drawn at their own sizes.
        self.assertTrue(b.wait(f"[...document.querySelectorAll(\"{logo} img\")].length === 2 && [...document.querySelectorAll(\"{logo} img\")].every(function (i) {{ return i.complete && i.naturalWidth > 0; }})"))
        sizes = b.js(f"[...document.querySelectorAll(\"{logo} [data-diffnote-image-side]\")].map(function (s) {{ var i = s.querySelector('img'); return s.dataset.diffnoteImageSide + ':' + i.naturalWidth + 'x' + i.naturalHeight; }})")
        self.assertEqual(sizes, ["old:4x3", "new:6x2"])
        self.assertTrue(b.wait(f"document.querySelector(\"{logo} figcaption small\").textContent === '4 × 3'"))
        self.assertTrue(b.js(f"document.querySelector(\"{logo} img\").src.includes('/api/blobs/sha256:')"))
        # A picture that came has only its new side. An icon is a picture too.
        fresh = f"{CUR} section.diffnote-file[data-diffnote-file='new.png']"
        self.assertEqual(b.js(f"[...document.querySelectorAll(\"{fresh} [data-diffnote-image-side]\")].map(function (s) {{ return s.dataset.diffnoteImageSide; }})"), ["new"])
        icon = f"{CUR} section.diffnote-file[data-diffnote-file='app.ico']"
        self.assertTrue(b.wait(f"!!document.querySelector(\"{icon} img\") && document.querySelector(\"{icon} img\").complete && document.querySelector(\"{icon} img\").naturalWidth === 16"))
        # Pressing one shows it by itself, as a picture in a comment is.
        b.click(f"{logo} img")
        self.assertTrue(b.wait_exists(".diffnote-zoom"))
        b.escape()
        # Asked for, the two are compared pixel by pixel: the blocks that
        # differ are marked on both (here everything, in one block of 8).
        self.assertFalse(b.exists(f"{logo} [data-diffnote-pixel-marks]"), "not until asked: it is work")
        self.assertFalse(b.exists(f"{fresh} [data-diffnote-pixel-diff]"), "nothing to compare a picture that came with")
        b.click(f"{logo} [data-diffnote-pixel-diff]")
        self.assertTrue(b.wait(f"document.querySelector(\"{logo} [data-diffnote-pixel-note]\").textContent === '1 ブロックが異なります(面積の 100%)'"))
        self.assertEqual(b.count(f"{logo} [data-diffnote-pixel-marks]"), 2)
        # (Each is sized to its picture once drawn: waited for, not taken as it is at once.)
        marks = f"[...document.querySelectorAll(\"{logo} [data-diffnote-pixel-marks]\")].map(function (c) {{ return c.width + 'x' + c.height; }})"
        self.assertTrue(b.wait(f"{marks}.join(',') === '4x3,6x2'"), "each over its own picture: %s" % b.js(marks))
        # Shown by itself while compared, a picture carries its marks.
        b.click(f"{logo} img")
        self.assertTrue(b.wait("!!document.querySelector('.diffnote-zoom img') && document.querySelector('.diffnote-zoom img').src.startsWith('data:image/png')"))
        b.escape()
        b.click(f"{logo} [data-diffnote-pixel-diff]")
        self.assertTrue(b.wait(f"!document.querySelector(\"{logo} [data-diffnote-pixel-marks]\")"))
        # An exported page carries the pictures in itself.
        html = os.path.join(self.fresh("export"), "pictures.html")
        assert harness.diffnote("export", "-f", master, html).returncode == 0
        b.open("file://" + html, ready="!!document.querySelector('.diffnote-file')")
        b.click(f"{CUR} [data-diffnote-open-all]")
        self.assertTrue(b.wait(f"[...document.querySelectorAll(\"{logo} img\")].length === 2 && [...document.querySelectorAll(\"{logo} img\")].every(function (i) {{ return i.complete && i.naturalWidth > 0 && i.src.startsWith('data:image/png'); }})"))


class IgnorePresets(ServedCase):
    """Presets of files to leave out, made in ユーザー設定 and taken by a
    review's 設定 with one press."""

    def test_a_preset_is_made_once_and_taken_with_one_press(self):
        self.serve(self.login)
        b = self.b
        b.click("[data-diffnote-screen-open]")
        self.assertTrue(b.wait_exists("[data-diffnote-screen-nav=settings]"))
        b.click("[data-diffnote-screen-nav=settings]")
        self.assertTrue(b.wait_exists("[data-diffnote-ignore-presets]"))
        self.assertFalse(b.exists("[data-diffnote-ignore-preset]"), "none made yet: a note instead")
        # Made in ユーザー設定.
        b.click("[data-diffnote-screen-nav=user]")
        self.assertTrue(b.wait_exists("[data-diffnote-presets]"))
        b.click("[data-diffnote-preset-add]")
        self.assertTrue(b.wait_exists("[data-diffnote-preset='0']"))
        b.set_value("[data-diffnote-preset='0'] [data-diffnote-preset-name]", "ソース以外")
        b.set_value("[data-diffnote-preset='0'] [data-diffnote-preset-patterns]", "*.ts\n!src/auth/login.ts\n")
        b.click("[data-diffnote-presets-save]")
        self.assertTrue(b.wait_exists("[data-diffnote-presets-saved]"))
        with open(os.path.join(harness.USER_CONFIG_DIR, "config.json"), encoding="utf-8") as f:
            config = json.load(f)
        self.assertEqual(config["ignore_presets"], [{"name": "ソース以外", "patterns": "*.ts\n!src/auth/login.ts"}])
        # Taken in 設定, with one press: saved to the review at once.
        b.click("[data-diffnote-screen-nav=settings]")
        self.assertTrue(b.wait_exists("[data-diffnote-ignore-preset='ソース以外']"))
        b.click("[data-diffnote-ignore-preset='ソース以外']")
        self.assertTrue(b.wait_exists("[data-diffnote-ignore-preset-applied]"))
        self.assertEqual(b.value("[data-diffnote-setting-ignore-files]"), "*.ts\n!src/auth/login.ts")
        self.assertEqual(json.loads(harness.member(self.review, "settings.json"))["ignore"], "*.ts\n!src/auth/login.ts")
        self.assertFalse(b.exists("[data-diffnote-settings-dirty]"), "nothing left to save")
