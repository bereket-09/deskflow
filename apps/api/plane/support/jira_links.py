# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""
Turn Jira leftovers in imported HTML into Plane's own building blocks.

Imported descriptions and comments carry links to the old Jira site and people as plain links.
convert_html() rewrites them into the editor's mention nodes, written straight into the HTML:

  <mention-component id=".." entity_identifier="CTM-34" entity_name="issue">          work item smart link
  <mention-component id=".." entity_identifier="<user id>" entity_name="user_mention"> person chip

Nothing here points back to Jira: a key that does not exist in the workspace stays plain text, a person
who cannot be mapped stays as their name, and any other link to the Jira site is unlinked.
This never goes through the comment or issue API, so no notification is fired.
"""

import base64
import re
from urllib.parse import unquote
import uuid
from collections import Counter

from django.utils.html import strip_tags

from bs4 import BeautifulSoup, NavigableString, Tag

PLACEHOLDER_DOMAIN = "jira-import.invalid"

KEY = r"[A-Z][A-Z0-9_]+-\d+"
KEY_RE = re.compile(rf"\b({KEY})\b")
ATLASSIAN = r"https?://[a-z0-9.-]+\.atlassian\.net"
BROWSE_URL_RE = re.compile(rf"{ATLASSIAN}/browse/({KEY})[^\s\"'<>\]\[|]*", re.I)
# Jira wiki markup that survived the export: [label|https://x.atlassian.net/browse/KEY-1]
WIKI_TAIL_RE = re.compile(rf"\|\s*{ATLASSIAN}/browse/({KEY})[^\s\"'<>\]\[|]*\]", re.I)
WIKI_LINK_RE = re.compile(rf"\[[^\[\]|]*\|\s*{ATLASSIAN}/browse/({KEY})[^\s\"'<>\]\[|]*\]", re.I)
LOCAL_BROWSE_RE = re.compile(rf"^(?:/[^/]+)?/browse/({KEY})/?(?:[?#].*)?$", re.I)
ATTACHMENT_RE = re.compile(r"/rest/api/\d+/attachment/(?:content|thumbnail)/(\d+)")
ACCOUNT_RES = (
    re.compile(r"accountId=([^&\"'#]+)"),
    re.compile(r"/(?:jira/)?people/([^/?#\"']+)"),
    re.compile(r"/(?:secure/)?ViewProfile\.jspa\?name=([^&\"'#]+)"),
)
# Paths that only exist on the Jira site itself (the export kept them site-relative)
JIRA_RELATIVE_RE = re.compile(r"^/(?:rest/api|secure|images|jira|wiki|plugins|download|servicedesk)(?:/|$)", re.I)
ATLASSIAN_HOST_RE = re.compile(r"^https?://[a-z0-9.-]+\.atlassian\.net(?:/|$|\?|#)", re.I)


def account_slug(account_id):
    """How import_jira derives the placeholder user's e-mail from a Jira accountId."""
    return re.sub(r"[^a-z0-9]+", "-", account_id.lower()).strip("-")[-40:]


def _norm(name):
    return re.sub(r"\s+", " ", (name or "").replace("\xa0", " ")).strip().lstrip("@").strip().casefold()


class LinkContext:
    """What the converter needs to know about a workspace; every lookup is cached."""

    def __init__(self, workspace, prefix="", importer_users=None):
        from plane.db.models import FileAsset, Issue, ProjectMember, User, WorkspaceMember

        self.workspace = workspace
        self.prefix = prefix or ""
        self.importer_users = importer_users or {}  # jira accountId -> User (only during an import)
        self._Issue, self._FileAsset, self._ProjectMember = Issue, FileAsset, ProjectMember
        self._issues = {}
        self._assets = {}
        self._members = {}
        placeholders = User.objects.filter(
            email__endswith=f"@{PLACEHOLDER_DOMAIN}", member_workspace__workspace=workspace
        ).distinct()
        self.by_email = {u.email: u for u in placeholders}
        self.by_name = {}
        for user in placeholders:
            for name in {_norm(user.display_name), _norm(f"{user.first_name} {user.last_name}")}:
                if name:
                    self.by_name.setdefault(name, []).append(user)
        self._wm = WorkspaceMember

    # ---- work items -----------------------------------------------------------------------
    def plane_key(self, jira_key):
        """The key as it exists here (with the import prefix) or None when no such work item exists."""
        jira_key = jira_key.upper()
        if jira_key not in self._issues:
            project, _, number = jira_key.rpartition("-")
            found = None
            if number.isdigit():
                found = self._Issue.issue_objects.filter(
                    workspace=self.workspace, project__identifier=f"{self.prefix}{project}", sequence_id=int(number)
                ).exists()
            self._issues[jira_key] = f"{self.prefix}{jira_key}" if found else None
        return self._issues[jira_key]

    # ---- people ---------------------------------------------------------------------------
    def user_for_account(self, account_id):
        user = self.importer_users.get(account_id)
        return user or self.by_email.get(f"{account_slug(account_id)}@{PLACEHOLDER_DOMAIN}")

    def _project_members(self, project_id):
        if project_id not in self._members:
            self._members[project_id] = set(
                self._ProjectMember.objects.filter(project_id=project_id, is_active=True).values_list(
                    "member_id", flat=True
                )
            )
        return self._members[project_id]

    def user_for_name(self, name, project_id=None):
        candidates = self.by_name.get(_norm(name), [])
        if len(candidates) > 1 and project_id:
            members = self._project_members(project_id)
            candidates = [u for u in candidates if u.id in members] or candidates
        return candidates[0] if len(candidates) == 1 else None

    # ---- attachments ----------------------------------------------------------------------
    def attachment_url(self, jira_attachment_id):
        if jira_attachment_id not in self._assets:
            asset = self._FileAsset.objects.filter(
                workspace=self.workspace, external_source="jira", external_id=jira_attachment_id, issue_id__isnull=False
            ).first()
            self._assets[jira_attachment_id] = (
                f"/api/assets/v2/workspaces/{self.workspace.slug}/projects/{asset.project_id}"
                f"/issues/{asset.issue_id}/attachments/{asset.id}/"
                if asset and asset.project_id
                else None
            )
        return self._assets[jira_attachment_id]


class PlainKey(NavigableString):
    """A work item key that stays text because no such work item exists here."""


def mention(soup, entity_name, identifier):
    return soup.new_tag(
        "mention-component",
        attrs={"id": str(uuid.uuid4()), "entity_identifier": str(identifier), "entity_name": entity_name},
    )


def _account_id(href, rel):
    for text in (href or "", rel if isinstance(rel, str) else " ".join(rel or [])):
        for regex in ACCOUNT_RES:
            found = regex.search(text)
            if found and found.group(1) not in ("noopener", "noreferrer"):
                return found.group(1)
    return None


def _is_jira_href(href):
    return bool(href) and (bool(ATLASSIAN_HOST_RE.match(href)) or bool(JIRA_RELATIVE_RE.match(href)))


class _Converter:
    def __init__(self, html, ctx, project_id):
        self.soup = BeautifulSoup(html or "", "html.parser")
        self.ctx, self.project_id = ctx, project_id
        self.stats = Counter()
        self.other = Counter()  # kinds of Jira links that were unlinked

    # ---- building blocks ------------------------------------------------------------------
    def issue_node(self, jira_key):
        """A mention node for an existing work item, else the plain key."""
        plane_key = self.ctx.plane_key(jira_key)
        if plane_key is None:
            self.stats["issue_plain"] += 1
            return PlainKey(jira_key.upper())
        self.stats["issue_mention"] += 1
        return mention(self.soup, "issue", plane_key)

    def person_node(self, name, account_id=None):
        user = (self.ctx.user_for_account(account_id) if account_id else None) or self.ctx.user_for_name(
            name, self.project_id
        )
        if user is None:
            self.stats["user_plain"] += 1
            return NavigableString(re.sub(r"\s+", " ", name or "").strip())
        self.stats["user_mention"] += 1
        return mention(self.soup, "user_mention", user.id)

    # ---- passes ---------------------------------------------------------------------------
    def run(self):
        self.wiki_markup()
        self.macros()
        self.anchors()
        self.bare_urls()
        self.images()
        self.dedupe()
        return str(self.soup)

    def wiki_markup(self):
        """[TAL-1: title Status|https://x.atlassian.net/browse/TAL-1] split over several nodes -> one mention."""
        for node in list(self.soup.find_all(string=WIKI_TAIL_RE)):
            if node.parent is None or node.find_parent("mention-component"):
                continue
            while True:
                tail = WIKI_TAIL_RE.search(node)
                if not tail:
                    break
                key = tail.group(1)
                head = str(node)[: tail.start()]
                opener = head.rfind("[")
                removed_inside = False
                if opener == -1:
                    # the "[" sits in an earlier sibling of the same element
                    siblings, start = [], None
                    for sib in node.previous_siblings:
                        siblings.append(sib)
                        if isinstance(sib, NavigableString) and "[" in str(sib):
                            start = sib
                            break
                        if len(siblings) > 8:
                            break
                    if start is None:
                        before, after = head, str(node)[tail.end() :]
                    else:
                        for sib in siblings[:-1]:
                            sib.extract()
                        text = str(start)
                        before, after = text[: text.rfind("[")], str(node)[tail.end() :]
                        start.extract()
                        removed_inside = True
                else:
                    before, after = head[:opener], str(node)[tail.end() :]
                replacement = [NavigableString(before), self.issue_node(key), NavigableString(after)]
                anchor = node
                for piece in replacement:
                    anchor.insert_before(piece) if anchor is node else anchor.insert_after(piece)
                    anchor = piece
                node.extract()
                node = replacement[2]
                self.stats["wiki_markup"] += 1
                if not removed_inside and not str(node):
                    break

    def macros(self):
        """<span class="jira-issue-macro"> (icon, key, status lozenge) -> the key as a smart link."""
        for span in self.soup.select("span.jira-issue-macro"):
            link = span.find("a")
            key = None
            if link is not None:
                found = KEY_RE.search(link.get_text(" ", strip=True)) or LOCAL_BROWSE_RE.match(link.get("href", ""))
                key = found.group(1) if found else None
            if key is None:
                found = KEY_RE.search(span.get_text(" ", strip=True))
                key = found.group(1) if found else None
            if key is None:
                span.unwrap()
                continue
            span.replace_with(self.issue_node(key))

    def anchors(self):
        for a in list(self.soup.find_all("a")):
            if a.parent is None:
                continue
            href = (a.get("href") or "").strip()
            text = a.get_text(" ", strip=True)
            classes = a.get("class") or []
            account = _account_id(href, a.get("rel"))
            if "user-hover" in classes or (account and "ViewProfile" in href) or (account and "/people/" in href):
                a.replace_with(self.person_node(text, account))
                continue
            key = None
            found = BROWSE_URL_RE.search(href) or LOCAL_BROWSE_RE.match(href)
            if found:
                key = found.group(1)
            elif href in ("", "#") and (
                "external-link" in classes or "issue-link" in classes or "smart-link" in (a.get("title") or "")
            ):
                # imported earlier with its target blanked: the visible text still says which item it was
                found = BROWSE_URL_RE.search(text) or re.match(rf"^({KEY})\b", text)
                key = found.group(1) if found else None
            if key and (BROWSE_URL_RE.search(text) or re.match(rf"^{re.escape(key)}\b", text) or not text):
                a.replace_with(self.issue_node(key))
                continue
            if key and not _is_jira_href(href):
                continue  # a custom label on a local link: harmless, keep it
            if _is_jira_href(href) or (href == "#" and BROWSE_URL_RE.search(text)):
                self.unlink(a, href)

    def unlink(self, a, href):
        """Any other link to the Jira site: attachments point at our copy when we have one, the rest lose the link."""
        kind = "attachment" if ATTACHMENT_RE.search(href) else "other"
        if kind == "attachment":
            local = self.ctx.attachment_url(ATTACHMENT_RE.search(href).group(1))
            if local:
                a["href"] = local
                for junk in a.select("img.rendericon, sup"):
                    junk.decompose()
                self.stats["attachment_relinked"] += 1
                return
            self.other["attachment (file not imported)"] += 1
        else:
            m = re.match(r"^(?:https?://[a-z0-9.-]+\.atlassian\.net)?(/[^/?#]*(?:/[^/?#]*)?)", href)
            self.other[m.group(1) if m else "other"] += 1
        # unlink: keep the visible text. A link whose text is a bare Jira URL would still show Jira, so drop it.
        text = a.get_text(" ", strip=True)
        if ATLASSIAN_HOST_RE.match(text):
            a.decompose()
        else:
            a.unwrap()
        self.stats["jira_unlinked"] += 1

    def bare_urls(self):
        """Plain-text https://x.atlassian.net/browse/KEY-1 -> smart link; other bare Jira URLs are only counted."""
        for node in list(self.soup.find_all(string=re.compile("atlassian.net", re.I))):
            if (
                node.parent is None
                or node.find_parent(["mention-component", "script", "style"])
                or not isinstance(node, NavigableString)
            ):
                continue
            text = str(node)
            if not BROWSE_URL_RE.search(text):
                for url in re.findall(rf"{ATLASSIAN}[^\s\"'<>\]\[|]*", text):
                    self.other["bare text url (left as text): " + re.sub(r"^https?://[^/]+", "", url)[:40]] += 1
                continue
            pieces, pos = [], 0
            for m in BROWSE_URL_RE.finditer(text):
                pieces.append(NavigableString(text[pos : m.start()]))
                pieces.append(self.issue_node(m.group(1)))
                pos = m.end()
            pieces.append(NavigableString(text[pos:]))
            anchor = node
            for piece in pieces:
                anchor.insert_before(piece) if anchor is node else anchor.insert_after(piece)
                anchor = piece
            node.extract()

    def images(self):
        """Jira's own icons (issue type avatars) are not content."""
        for img in self.soup.find_all("img"):
            src = img.get("src") or ""
            if ATLASSIAN_HOST_RE.match(src) or JIRA_RELATIVE_RE.match(src):
                self.other["image from the Jira site (removed)"] += 1
                img.decompose()

    def dedupe(self):
        """TAL-1 title [Done|...TAL-1] leaves the same key twice in a row: keep one."""

        def ident(node):
            if isinstance(node, PlainKey):
                return str(node)
            if isinstance(node, Tag) and node.name == "mention-component" and node.get("entity_name") == "issue":
                return node.get("entity_identifier")
            return None

        for node in list(self.soup.find_all("mention-component", attrs={"entity_name": "issue"})) + list(
            self.soup.find_all(string=lambda t: isinstance(t, PlainKey))
        ):
            if node.parent is None or ident(node) is None:
                continue
            sib = node.next_sibling
            while isinstance(sib, NavigableString) and not isinstance(sib, PlainKey) and not str(sib).strip():
                sib = sib.next_sibling
            if (
                sib is not None
                and ident(sib) is not None
                and ident(sib).split("-", 1)[-1] == ident(node).split("-", 1)[-1]
                and (ident(sib).endswith(ident(node)) or ident(node).endswith(ident(sib)))
            ):
                if isinstance(sib, Tag):
                    self.stats["issue_mention"] -= 1
                else:
                    self.stats["issue_plain"] -= 1
                sib.extract()


def convert_html(html, ctx, project_id=None):
    """Return (new_html, stats, other_link_kinds). The input is returned untouched when nothing needed fixing."""
    if not html or not re.search(r"atlassian|user-hover|jira-issue-macro|/rest/api/|/browse/|\|https?://", html):
        return html, Counter(), Counter()
    converter = _Converter(html, ctx, project_id)
    new_html = converter.run()
    if not any(converter.stats.values()) and not converter.other:
        return html, converter.stats, converter.other
    return new_html, converter.stats, converter.other


def restore_people(current_html, original_html, ctx, people=None):
    """Turn plain names left behind by an earlier run into person chips, using the accountIds in the original Jira HTML.

    A name that stayed plain (no placeholder existed then) is paired, in order, with the person links of the original
    that name the same person; `people` (PlaceholderUsers) creates a placeholder when none exists. Returns (new_html, number_of_chips_added)."""
    if not current_html or not original_html:
        return current_html, 0
    original = BeautifulSoup(original_html, "html.parser")
    wanted = []
    for a in original.find_all("a"):
        account = unquote(_account_id((a.get("href") or "").strip(), a.get("rel")) or "")
        if account and ("user-hover" in (a.get("class") or []) or "ViewProfile" in (a.get("href") or "")):
            name = a.get_text(" ", strip=True)
            user = ctx.user_for_account(account)
            if user is None and people is not None and _norm(name) in _norm(BeautifulSoup(current_html, "html.parser").get_text(" ")):
                # a person seen only in this text: give them a placeholder user now
                user = people.for_person({"accountId": account, "displayName": name})
            if user is not None:
                wanted.append((_norm(name), user))
    if not wanted:
        return current_html, 0
    soup = BeautifulSoup(current_html, "html.parser")
    added = 0
    for name, user in wanted:
        for node in soup.find_all(string=True):
            if node.find_parent(["mention-component", "a"]) is not None:
                continue
            text = str(node)
            at = _norm(text).find(name) if name else -1
            if at < 0:
                continue
            match = re.search(r"@?\s*".join(re.escape(part) for part in name.split()), text, re.I)
            if not match:
                continue
            chip = mention(soup, "user_mention", user.id)
            before, after = NavigableString(text[: match.start()]), NavigableString(text[match.end() :])
            node.replace_with(before)
            before.insert_after(chip)
            chip.insert_after(after)
            added += 1
            break
    return (str(soup) if added else current_html), added


def write_html(kind, pk, html, binary=None):
    """Plain UPDATEs: no save(), so no signals, activity or notifications, and updated_at keeps its value."""
    from plane.db.models import Issue, IssueComment

    if kind == "issue":
        # description_binary is what the editor opens first; clearing it makes it load description_html
        Issue.objects.filter(pk=pk).update(
            description_html=html,
            description_stripped=strip_tags(html) if html else None,
            description_binary=base64.b64decode(binary) if binary else None,
        )
    else:
        IssueComment.objects.filter(pk=pk).update(comment_html=html, comment_stripped=strip_tags(html) if html else "")
