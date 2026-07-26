"""Claude Code が読み込んでいるものを1枚のHTMLにまとめる（外部依存なし）。

    python context_view.py [プロジェクトのパス] [--out 出力先.html]

プロジェクトのパスを省略した場合は、環境変数 CLAUDE_PROJECT_DIR、
それも無ければカレントディレクトリを使う。

すべてローカルのファイルとセッション記録だけを読む。外部への通信は一切しない。
"""

import argparse
import glob
import json
import os
import re
import sys
import tempfile
from datetime import datetime

HOME = os.path.expanduser("~")
CLAUDE_HOME = os.path.join(HOME, ".claude")
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(SCRIPT_DIR, "template.html")

MANAGED_SETTINGS = [
    r"C:\ProgramData\ClaudeCode\managed-settings.json",
    "/Library/Application Support/ClaudeCode/managed-settings.json",
    "/etc/claude-code/managed-settings.json",
]
MANAGED_CLAUDE_MD = [
    r"C:\Program Files\ClaudeCode\CLAUDE.md",
    "/Library/Application Support/ClaudeCode/CLAUDE.md",
    "/etc/claude-code/CLAUDE.md",
]

# 値に秘密が入りうるキー。人に見せる可能性を考えて伏せる。
SECRET_KEY = re.compile(r"(key|token|secret|password|passwd|credential|auth)", re.I)


# ------------------------------------------------------------ 小さな道具
def est_tokens(text):
    """トークン数の概算。正確な値は Claude Code の /context で確認すること。

    英数字は約4文字で1トークン、日本語などの非ASCIIは1文字あたり約0.9トークン
    として見積もる。あくまで桁を把握するための目安。
    """
    if not text:
        return 0
    ascii_n = sum(1 for c in text if ord(c) < 128)
    return int(round(ascii_n / 4.0 + (len(text) - ascii_n) * 0.9))


def read_text(path, limit_lines=None, limit_bytes=None):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return ""
    if limit_bytes and len(text.encode("utf-8")) > limit_bytes:
        text = text.encode("utf-8")[:limit_bytes].decode("utf-8", "ignore")
    if limit_lines:
        lines = text.splitlines()
        if len(lines) > limit_lines:
            text = "\n".join(lines[:limit_lines]) + "\n\n…（ここまでが読み込まれる範囲）"
    return text


def item(name, body, path="", desc="", scope="", flag=""):
    return {"name": name, "description": desc, "filePath": path, "body": body,
            "scopeLabel": scope, "flag": flag, "tokens": est_tokens(body)}


def frontmatter(text):
    """SKILL.md 等の先頭 YAML から name / description を雑に取り出す。"""
    out = {}
    if not text.startswith("---"):
        return out
    end = text.find("\n---", 3)
    if end < 0:
        return out
    for line in text[3:end].splitlines():
        m = re.match(r"^(name|description|model)\s*:\s*(.+?)\s*$", line)
        if m:
            out[m.group(1)] = m.group(2).strip("\"'")
    return out


# ------------------------------------------------------------ 収集（順番順）
def collect_settings(proj):
    """順番1: 設定ファイル。読み込み順＝上書き順に並べる。"""
    targets = [(p, "会社共通（管理者が配布）") for p in MANAGED_SETTINGS]
    targets += [
        (os.path.join(CLAUDE_HOME, "settings.json"), "あなた個人（すべてのプロジェクト）"),
        (os.path.join(proj, ".claude", "settings.json"), "このプロジェクト（チームで共有）"),
        (os.path.join(proj, ".claude", "settings.local.json"), "この端末だけ（共有されない）"),
    ]
    out = []
    for path, label in targets:
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                body = json.dumps(mask(json.load(f)), ensure_ascii=False, indent=2)
        except (ValueError, OSError) as e:
            body = "（読み取れませんでした: %s）" % e
        out.append(item(os.path.basename(path), body, path, label))
    return out


def mask(obj):
    if isinstance(obj, dict):
        return {k: ("********" if SECRET_KEY.search(k) and isinstance(v, str)
                    else mask(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask(v) for v in obj]
    return obj


def collect_hooks(proj):
    """設定ファイルからフック定義だけを抜き出す。"""
    out = []
    sources = [(os.path.join(CLAUDE_HOME, "settings.json"), "全体")]
    sources += [(os.path.join(proj, ".claude", n), "プロジェクト")
                for n in ("settings.json", "settings.local.json")]
    for path, scope in sources:
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                hooks = (json.load(f) or {}).get("hooks") or {}
        except (ValueError, OSError):
            continue
        for event, entries in hooks.items():
            for e in (entries or []):
                matcher = e.get("matcher") or "すべて"
                body = json.dumps(mask(e), ensure_ascii=False, indent=2)
                out.append(item("%s  %s" % (event, matcher), body, path,
                                "実行タイミング: %s" % event, scope))
    return out


def collect_memory(proj):
    """順番3: 自動メモリ。MEMORY.md だけが起動時に読まれる。"""
    slug = re.sub(r"[:\\/_.]", "-", proj)
    mem_dir = os.path.join(CLAUDE_HOME, "projects", slug, "memory")
    if not os.path.isdir(mem_dir):
        cands = glob.glob(os.path.join(CLAUDE_HOME, "projects", "*", "memory"))
        base = os.path.basename(proj).replace("_", "-").lower()
        cands = [c for c in cands if base in c.lower()]
        if not cands:
            return []
        mem_dir = cands[0]
    out = []
    index = os.path.join(mem_dir, "MEMORY.md")
    if os.path.exists(index):
        # 起動時に読まれるのは先頭200行または25KBまで
        out.append(item("MEMORY.md", read_text(index, 200, 25 * 1024), index,
                        "毎回読まれる目次", "起動時に読まれる"))
    for path in sorted(glob.glob(os.path.join(mem_dir, "*.md"))):
        if os.path.basename(path) == "MEMORY.md":
            continue
        text = read_text(path)
        fm = frontmatter(text)
        out.append(item(fm.get("name") or os.path.basename(path), text, path,
                        fm.get("description", ""), "", "必要な時だけ読まれる"))
    return out


def collect_mcp(proj):
    """順番5: MCP。セッションの記録から説明文とツール名を復元する。"""
    jsonl = find_session_jsonl(proj)
    instructions, tools = {}, {}
    if jsonl:
        with open(jsonl, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"attachment"' not in line:
                    continue
                try:
                    a = json.loads(line).get("attachment") or {}
                except ValueError:
                    continue
                if a.get("type") == "mcp_instructions_delta":
                    names, blocks = a.get("addedNames") or [], a.get("addedBlocks") or []
                    for i, nm in enumerate(names):
                        b = blocks[i] if i < len(blocks) else ""
                        if isinstance(b, dict):
                            b = b.get("text") or json.dumps(b, ensure_ascii=False)
                        instructions[norm(nm)] = (nm, b or "")
                elif a.get("type") == "deferred_tools_delta":
                    for nm in (a.get("addedNames") or []):
                        parts = nm.split("__")
                        if nm.startswith("mcp__") and len(parts) >= 3:
                            tools.setdefault(parts[1], []).append(parts[2])

    servers = {}
    for prefix, names in tools.items():
        servers[norm(prefix)] = {"name": prefix.replace("_", " "),
                                 "tools": sorted(set(names)), "body": ""}
    for key, (nm, body) in instructions.items():
        servers.setdefault(key, {"name": nm, "tools": [], "body": ""})
        servers[key].update(name=nm, body=body)

    # 設定ファイルにあるのに一度も読み込まれていないサーバーも拾う
    for path in [os.path.join(proj, ".mcp.json"),
                 os.path.join(proj, ".claude", "settings.json"),
                 os.path.join(CLAUDE_HOME, "settings.json")]:
        if not os.path.exists(path):
            continue
        try:
            with open(path, encoding="utf-8") as f:
                declared = (json.load(f) or {}).get("mcpServers") or {}
        except (ValueError, OSError):
            continue
        for nm in declared:
            servers.setdefault(norm(nm), {"name": nm, "tools": [], "body": ""})

    out = []
    for s in servers.values():
        parts = []
        if s["body"]:
            parts.append("【このサーバーがAIに渡している説明文（全文）】\n\n" + s["body"].strip())
        else:
            parts.append("【説明文は渡されていません】")
        if s["tools"]:
            parts.append("【使えるツール %d 個（起動時は名前だけが読まれ、"
                         "詳しい使い方は必要になった時に取りに行く）】\n" % len(s["tools"])
                         + "\n".join("・" + t for t in s["tools"]))
        else:
            parts.append("【このセッションではツールが読み込まれていません】\n"
                         "設定には書かれていますが、接続できていない可能性があります。")
        # 認証用ツールしか無い＝まだつないでいない
        unconnected = bool(s["tools"]) and all(
            t.startswith(("authenticate", "complete_authentication")) for t in s["tools"])
        out.append(item(
            s["name"], "\n\n".join(parts), "",
            "ツール %d 個" % len(s["tools"]),
            "ツール %d 個" % len(s["tools"]),
            "未接続" if unconnected else ("" if s["tools"] else "読み込まれていない")))
    out.sort(key=lambda x: -len(x["body"]))
    return out


def norm(name):
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def find_session_jsonl(proj):
    base = os.path.join(CLAUDE_HOME, "projects")
    d = os.path.join(base, re.sub(r"[:\\/_.]", "-", proj))
    if not os.path.isdir(d):
        key = os.path.basename(proj).replace("_", "-").lower()
        cands = [p for p in glob.glob(os.path.join(base, "*")) if key in p.lower()]
        if not cands:
            return None
        d = cands[0]
    files = glob.glob(os.path.join(d, "*.jsonl"))
    return max(files, key=os.path.getmtime) if files else None


def collect_md_dir(roots, pattern, scope_labels):
    """.claude/agents/ や .claude/commands/ のような単純な markdown 置き場。"""
    out = []
    for root, scope in zip(roots, scope_labels):
        for path in sorted(glob.glob(os.path.join(root, pattern))):
            text = read_text(path)
            if not text.strip():
                continue
            fm = frontmatter(text)
            out.append(item(fm.get("name") or os.path.splitext(os.path.basename(path))[0],
                            text, path, fm.get("description", ""), scope))
    return out


def collect_skills(proj):
    """順番6: スキル。起動時に読まれるのは name と description だけ。"""
    out = []
    for root, scope in [(os.path.join(proj, ".claude", "skills"), "プロジェクト"),
                        (os.path.join(CLAUDE_HOME, "skills"), "全体")]:
        for path in sorted(glob.glob(os.path.join(root, "*", "SKILL.md"))):
            text = read_text(path)
            fm = frontmatter(text)
            name = fm.get("name") or os.path.basename(os.path.dirname(path))
            desc = fm.get("description", "")
            body = text if len(text) <= 3000 else text[:3000] + (
                "\n\n…（以下省略：全文は上記パスを参照。"
                "スキルの中身は呼び出した時だけ読まれる）")
            it = item(name, body, path, desc, scope)
            # 起動時に読まれるのは説明文だけなので、その分だけを別に数える
            it["startupTokens"] = est_tokens(name + ": " + desc)
            out.append(it)
    return out


def collect_claude_md(proj):
    """順番7: CLAUDE.md。広い範囲から狭い範囲へ、読み込まれる順に並べる。"""
    out = []
    for path in MANAGED_CLAUDE_MD:
        if os.path.exists(path):
            out.append(item("CLAUDE.md", read_text(path), path, "会社共通（管理者が配布）"))
    for path, label in [(os.path.join(CLAUDE_HOME, "CLAUDE.md"), "あなた個人（すべてのプロジェクト）")]:
        if os.path.exists(path):
            out.append(item("CLAUDE.md", read_text(path), path, label))

    # ルートから作業ディレクトリへ向かって各階層をたどる
    parts, cur, chain = os.path.abspath(proj), None, []
    while True:
        chain.append(parts)
        nxt = os.path.dirname(parts)
        if nxt == parts:
            break
        parts = nxt
    for d in reversed(chain):
        for rel, label in [("CLAUDE.md", "このプロジェクト（チームで共有）"),
                           (os.path.join(".claude", "CLAUDE.md"), "このプロジェクト（チームで共有）"),
                           ("CLAUDE.local.md", "この端末だけ（共有されない）")]:
            path = os.path.join(d, rel)
            if os.path.exists(path):
                out.append(item(os.path.basename(path), read_text(path), path, label))
    return out


def collect_rules(proj):
    """順番8: ルール。paths 指定のないものだけが起動時に読まれる。"""
    out = []
    for root, scope in [(os.path.join(CLAUDE_HOME, "rules"), "全体"),
                        (os.path.join(proj, ".claude", "rules"), "プロジェクト")]:
        for path in sorted(glob.glob(os.path.join(root, "**", "*.md"), recursive=True)):
            text = read_text(path)
            conditional = bool(re.search(r"^\s*paths\s*:", text[:400], re.M))
            out.append(item(os.path.basename(path), text, path,
                            "条件つき（該当ファイルを読んだ時だけ）" if conditional else "毎回読まれる",
                            scope, "条件つき" if conditional else ""))
    return out


# ------------------------------------------------------------------ 本体
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project", nargs="?", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    proj = os.path.abspath(args.project or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    if not os.path.isdir(proj):
        sys.exit("フォルダが見つかりません: %s" % proj)

    items = {
        "settings":    collect_settings(proj),
        "hooks":       collect_hooks(proj),
        "memory":      collect_memory(proj),
        "mcpServers":  collect_mcp(proj),
        "skills":      collect_skills(proj),
        "agents":      collect_md_dir(
            [os.path.join(proj, ".claude", "agents"), os.path.join(CLAUDE_HOME, "agents")],
            "*.md", ["プロジェクト", "全体"]),
        "configFiles": collect_claude_md(proj),
        "rules":       collect_rules(proj),
        "commands":    collect_md_dir(
            [os.path.join(proj, ".claude", "commands"), os.path.join(CLAUDE_HOME, "commands")],
            "*.md", ["プロジェクト", "全体"]),
    }

    def total(key, field="tokens", where=lambda i: True):
        return sum(i.get(field, 0) for i in items[key] if where(i))

    stats = {
        "projectClaudeTokens": total("configFiles", where=lambda i: "プロジェクト" in i["scopeLabel"]),
        "globalClaudeTokens":  total("configFiles", where=lambda i: "あなた個人" in i["scopeLabel"]),
        "skillsDescTokens":    total("skills", "startupTokens"),
        "autoMemoryTokens":    total("memory", where=lambda i: i["name"] == "MEMORY.md"),
        "rulesTokens":         total("rules", where=lambda i: i["flag"] != "条件つき"),
        "mcpToolsTokens":      total("mcpServers"),
    }

    payload = {
        "project": os.path.basename(proj),
        "projectPath": proj,
        "generatedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "contextStats": stats,
        "items": items,
        "notes": {},
        "sessionFile": find_session_jsonl(proj) or "",
    }

    out_path = args.out or os.path.join(
        tempfile.gettempdir(), "claude-context-view-%s.html" % os.path.basename(proj))
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    blob = json.dumps(payload, ensure_ascii=False).replace("</script", "<\\/script")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(tpl.replace("__DATA__", blob))

    print(out_path)
    print("  project: %s" % proj)
    for k, v in items.items():
        print("  %-12s %3d 件 / 約 %6d トークン" % (k, len(v), sum(i["tokens"] for i in v)))


if __name__ == "__main__":
    main()
