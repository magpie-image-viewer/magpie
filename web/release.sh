#!/usr/bin/env bash
# web/release.sh - publish a release of Magpie: tag magpie, sharplib, crxfast and imgcore with one version, build the
# browser version from the tagged commits, check it, publish it on GitHub Pages (the gh-pages branch), check the live
# site, then push main and the tags of all four repositories.
#   web/release.sh [--no-push] VERSION FILE.CR3...
# VERSION is V<major>.<minor> or V<major>.<minor>.<patch> (the first is V2.0). FILE.CR3... are the frames the page
# check and the live check analyse (read only): at least 11 CR3s of single-tile bodies, with a Sharp to Unsure frame
# after the first, which web/tests/page_check.mjs needs for its ten-marks, Info card and next-frame checks. --no-push stops after the checks of the
# local build: nothing leaves this machine.
# Needs: emcc on PATH (source emsdk_env.sh), node, google-chrome-stable (or CHROME), git, gh (logged in), and the sibling
# checkouts (CRXFAST_SRC, SHARP_SRC, IMGCORE_SRC, TURBOJPEG_SRC; default beside this repository; libjpeg-turbo at 3.2.1).
# Scratch: MAGPIE_RELEASE_DIR (default $MAGPIE_SCRATCH/magpie-release, else the system temp folder); the page check's
# viewer port MAGPIE_RELEASE_PORT (default 8109).
# Every step can be run again: a tag that already names HEAD is kept, a site that did not change is not committed.
set -euo pipefail
push=1
[ "${1:-}" = --no-push ] && { push=0; shift; }
TAG=${1:?usage: web/release.sh [--no-push] VERSION FILE.CR3...}
shift
[ $# -ge 11 ] || { echo "give at least 11 CR3 files, among them a Sharp to Unsure frame after the first (the page check needs them)" >&2; exit 2; }
[[ $TAG =~ ^V[0-9]+\.[0-9]+(\.[0-9]+)?$ ]] || { echo "VERSION must look like V2.0 or V2.0.1, not $TAG" >&2; exit 2; }
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/.." && pwd)
CRXFAST_SRC=$(cd "${CRXFAST_SRC:-$repo/../crxfast}" && pwd)
SHARP_SRC=$(cd "${SHARP_SRC:-$repo/../sharplib}" && pwd)
IMGCORE_SRC=$(cd "${IMGCORE_SRC:-$repo/../imgcore}" && pwd)
TURBOJPEG_SRC=$(cd "${TURBOJPEG_SRC:-$repo/../libjpeg-turbo}" && pwd)
W=${MAGPIE_RELEASE_DIR:-${MAGPIE_SCRATCH:-${TMPDIR:-/tmp}}/magpie-release}
mkdir -p "$W"
W=$(cd "$W" && pwd)
export CRXFAST_SRC SHARP_SRC IMGCORE_SRC TURBOJPEG_SRC
PORT=${MAGPIE_RELEASE_PORT:-8109}
FILES=()
for f in "$@"; do FILES+=("$(realpath "$f")"); done
say() { printf '\n== %s\n' "$*"; }
die() { echo "release: $*" >&2; exit 1; }
for t in emcc node git gh; do command -v $t >/dev/null || die "$t not found"; done

say "1. the four repositories: on main, nothing uncommitted, not behind origin"
REPOS=("magpie:$repo" "sharplib:$SHARP_SRC" "crxfast:$CRXFAST_SRC" "imgcore:$IMGCORE_SRC")
for e in "${REPOS[@]}"; do
  n=${e%%:*} d=${e#*:}
  [ "$(git -C "$d" rev-parse --abbrev-ref HEAD)" = main ] || die "$n: not on main"
  [ -z "$(git -C "$d" status --porcelain --untracked-files=no)" ] || die "$n: uncommitted changes"
  git -C "$d" fetch -q origin main
  git -C "$d" merge-base --is-ancestor origin/main HEAD || die "$n: behind or apart from origin/main (pull first)"
  t=$(git -C "$d" rev-parse -q --verify "refs/tags/$TAG^{commit}" || true)
  [ -z "$t" ] || [ "$t" = "$(git -C "$d" rev-parse HEAD)" ] || die "$n: tag $TAG exists on another commit"
  r=$(git -C "$d" ls-remote --tags origin "refs/tags/$TAG^{}" | cut -f1)
  [ -z "$r" ] || [ "$r" = "$(git -C "$d" rev-parse HEAD)" ] || die "$n: origin has tag $TAG on another commit"
  echo "$n $(git -C "$d" rev-parse --short HEAD) ($(git -C "$d" rev-list --count origin/main..HEAD) commits not on origin yet)"
done
[ "$(git -C "$TURBOJPEG_SRC" describe --tags --exact-match 2>/dev/null)" = 3.2.1 ] || die "libjpeg-turbo is not at its tag 3.2.1"
[ -z "$(git -C "$TURBOJPEG_SRC" status --porcelain --untracked-files=no)" ] || die "libjpeg-turbo: uncommitted changes"

say "2. tags $TAG (annotated, local)"
for e in "${REPOS[@]}"; do
  n=${e%%:*} d=${e#*:}
  if git -C "$d" rev-parse -q --verify "refs/tags/$TAG" >/dev/null; then echo "$n: $TAG already on HEAD"
  else git -C "$d" tag -a "$TAG" -m "Magpie $TAG ($n)" && echo "$n: tagged $TAG"; fi
done

say "3. build from clean checkouts of the tags"
src="$W/src"
rm -rf "$src" "$W/site" "$W/site.build"
for e in "${REPOS[@]}"; do git -C "${e#*:}" worktree prune; done
mkdir -p "$src"
for e in "${REPOS[@]}"; do git -C "${e#*:}" worktree add -q --detach "$src/${e%%:*}" "$TAG"; done
cleanup() { for e in "${REPOS[@]}"; do git -C "${e#*:}" worktree remove --force "$src/${e%%:*}" 2>/dev/null || true; done; }
trap cleanup EXIT
CRXFAST_SRC="$src/crxfast" SHARP_SRC="$src/sharplib" IMGCORE_SRC="$src/imgcore" MAGPIE_PYTHON="${MAGPIE_PYTHON:-$( [ -x "$repo/.venv/bin/python" ] && echo "$repo/.venv/bin/python" || echo python3 )}" \
  WEB_BUILD_DIR="$W/site.build" bash "$src/magpie/web/build.sh" "$W/site"
node -e '
const b = require("fs").readFileSync(process.argv[1], "utf8"), j = JSON.parse(b.slice(b.indexOf("{"), b.lastIndexOf("}") + 1));
for (const k of ["git", "sharplib", "crxfast", "imgcore"]) {
  const s = j[k] || {};
  if (s.release !== process.argv[2] || s.dirty !== false) { console.error("build info: " + k + " is " + JSON.stringify(s) + ", not the clean tag " + process.argv[2]); process.exit(1); }
}
console.log("build info names " + process.argv[2] + " in all four repositories, none dirty");
' "$W/site/web/app/buildinfo.js" "$TAG"

say "4. checks of the built site"
# (Emscripten's runtime makes /home/web_user in its in-memory file system: not a path of this machine)
paths=$(grep -rIoh -E '/home/[A-Za-z0-9_.-]+|/run/media/[A-Za-z0-9_.-]+|/Users/[A-Za-z0-9_.-]+|[A-Z]:\\Users\\[A-Za-z0-9_.-]+' "$W/site" | grep -vx '/home/web_user' | sort -u || true)
[ -z "$paths" ] || { echo "$paths"; die "a local path in the built site (above)"; }
echo "no local path in the built site"
(cd "$src/magpie" && node web/tests/ui_text_check.mjs) || die "the page text has banned phrases (web/tests/ui_text_check.mjs)"
node "$src/magpie/web/tests/blocklist_check.mjs" "$W/site" "$W/lists" || die "an ad or tracker block list stops part of the site"
rm -rf "$W/pc" && mkdir -p "$W/pc/shots" "$W/pc/tmp"
if node "$src/magpie/web/tests/page_check.mjs" "$W/site" "$W/pc/shots" "$W/pc/tmp" "${FILES[@]}" --port "$PORT" >"$W/pc/log" 2>&1; then tail -1 "$W/pc/log"
else grep -E '^FAIL|checks failed' "$W/pc/log" | head -20; die "the page check failed (log $W/pc/log, screenshots in $W/pc/shots)"; fi
[ $push = 1 ] || { say "--no-push: the build passed its checks; nothing was published or pushed (tags $TAG stay local)"; exit 0; }

say "5. publish on GitHub Pages (the gh-pages branch)"
slug=$(cd "$repo" && gh repo view --json nameWithOwner --jq .nameWithOwner)
pages="$W/pages"
git -C "$repo" worktree remove --force "$pages" 2>/dev/null || true
git -C "$repo" fetch -q origin gh-pages
git -C "$repo" worktree add -q --force -B gh-pages "$pages" origin/gh-pages
trap 'cleanup; git -C "$repo" worktree remove --force "$pages" 2>/dev/null || true' EXIT
git -C "$pages" rm -rq --ignore-unmatch .
cp -R "$W/site/." "$pages/"
git -C "$pages" add -A
if git -C "$pages" diff --cached --quiet; then echo "the site did not change"
else
  git -C "$pages" commit -q --no-verify -m "site: Magpie $TAG (magpie $(git -C "$repo" rev-parse --short "$TAG"), sharplib $(git -C "$SHARP_SRC" rev-parse --short "$TAG"), crxfast $(git -C "$CRXFAST_SRC" rev-parse --short "$TAG"), imgcore $(git -C "$IMGCORE_SRC" rev-parse --short "$TAG"))"
  git -C "$pages" push -q origin gh-pages
fi
want=$(git -C "$pages" rev-parse HEAD)
for _ in $(seq 1 90); do
  st=$(gh api "repos/$slug/pages/builds/latest" --jq '.status + " " + .commit' 2>/dev/null || true)
  [ "$st" = "built $want" ] && break
  [ "${st%% *}" = errored ] && die "the Pages build failed: $st"
  sleep 10
done
[ "$st" = "built $want" ] || die "the Pages build did not finish (last: $st)"
url=$(gh api "repos/$slug/pages" --jq .html_url)
echo "published: $url"

say "6. the live site"
sleep 30 # the Pages CDN serves the new files within a minute of the build
rm -rf "$W/live" && mkdir -p "$W/live"
node "$src/magpie/web/tests/live_check.mjs" "$url" "$W/site" "$W/live" "${FILES[@]}" || die "the live site check failed (screenshot $W/live/live.png); main and the tags were not pushed"

say "7. push main and the tags $TAG"
for e in "${REPOS[@]}"; do git -C "${e#*:}" push -q origin main "refs/tags/$TAG" && echo "${e%%:*}: pushed"; done
say "released $TAG: $url"
