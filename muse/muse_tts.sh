#!/bin/zsh
# muse_tts.sh — MacのMuseアプリに原稿を渡して音声を作らせ、~/Downloads に保存する
# 使い方: muse_tts.sh <原稿テキストのパス> [生成待ち秒数(既定900)] [必要アイドル秒(既定180)]
# 成功時: 保存されたファイルのフルパスを標準出力に1行出す。失敗時は exit 1。
# 前提: Grok Bot にアクセシビリティ権限、Museがメインチャット表示、
#       ~/muse-automation/muse_click（click.swift を swiftc -O click.swift -o muse_click でビルドした実クリック用）。
# 安全策: 削除・移動・上書きは一切しない。作るのは mktemp の /tmp 新規ファイルだけ。
#         キー入力・クリックの直前に毎回 Muse を最前面にして frontmost を確認。
#         ユーザー操作中（HIDIdleTime < 必要アイドル秒）は待つ。
#         入力欄が空でない／貼り付け結果が依頼文と一致しない場合は送信しない。
set -u
SCRIPT_FILE="$1"; WAIT_SEC="${2:-900}"; NEED_IDLE="${3:-180}"
DIR="$HOME/muse-automation"; CLICK="$DIR/muse_click"
log(){ print -u2 "[muse_tts $(date +%H:%M:%S)] $*"; }
die(){ log "ERROR: $*"; [[ -n "${CLIP_BAK:-}" ]] && pbcopy < "$CLIP_BAK"; exit 1; }
[[ -f "$SCRIPT_FILE" ]] || die "原稿がない: $SCRIPT_FILE"
[[ -x "$CLICK" ]] || die "$CLICK がない"

idle_sec(){ ioreg -c IOHIDSystem | awk '/HIDIdleTime/ {print int($NF/1000000000); exit}'; }
wait_idle(){ local n=0; while (( $(idle_sec) < NEED_IDLE )); do (( n++ > 120 )) && die "ユーザー操作が続くため中止"; log "ユーザー操作中のため待機"; sleep 30; done; }

AS_FIND=$(mktemp /tmp/muse_find.XXXXXX)
cat > "$AS_FIND" <<'EOF'
on run argv
set target to item 1 of argv
set which to item 2 of argv
set roleFilter to item 3 of argv
tell application "System Events"
  tell process "Muse"
    set ec to entire contents of (first window whose name is "Muse")
    set idx to 0
    repeat with i from 1 to count of ec
      set e to item i of ec
      set d to ""
      set t to ""
      set r to ""
      try
        set d to (description of e) as text
      end try
      try
        set t to (title of e) as text
      end try
      try
        set r to (role of e) as text
      end try
      if (d contains target or t contains target) and (roleFilter is "any" or r is roleFilter) then
        set idx to i
        if which is "first" then exit repeat
      end if
    end repeat
    if idx is 0 then return "notfound"
    set e to item idx of ec
    set p to position of e
    set z to size of e
    return ((item 1 of p) as text) & " " & ((item 2 of p) as text) & " " & ((item 1 of z) as text) & " " & ((item 2 of z) as text)
  end tell
end tell
end run
EOF
AS_COUNT=$(mktemp /tmp/muse_count.XXXXXX)
cat > "$AS_COUNT" <<'EOF'
on run argv
set target to item 1 of argv
set n to 0
tell application "System Events"
  tell process "Muse"
    repeat with e in (entire contents of (first window whose name is "Muse"))
      try
        if ((description of e) as text) contains target then set n to n + 1
      end try
    end repeat
  end tell
end tell
return n
end run
EOF
AS_ACT=$(mktemp /tmp/muse_act.XXXXXX)
cat > "$AS_ACT" <<'EOF'
on run argv
  tell application "Muse" to activate
  delay 0.7
  tell application "System Events"
    set fp to name of (first application process whose frontmost is true)
    if fp is not "Muse" then return "NOTFRONT " & fp
    set act to item 1 of argv
    if act is "paste" then
      keystroke "v" using command down
    else if act is "selectall" then
      keystroke "a" using command down
    else if act is "copy" then
      keystroke "c" using command down
    else if act is "right" then
      key code 124
    else if act is "enter" then
      key code 36
    else if act is "esc" then
      key code 53
    else if act is "cmdoptl" then
      keystroke "l" using {command down, option down}
    end if
    delay 0.6
  end tell
  return "OK"
end run
EOF
act(){ local r; r=$(osascript "$AS_ACT" "$@" 2>&1); [[ "$r" == OK* ]] || die "操作 $1 失敗/最前面でない: $r"; }
click(){ act none; "$CLICK" "$1" "$2" >/dev/null; sleep 0.8; }
find_el(){ osascript "$AS_FIND" "$1" "${2:-last}" "${3:-any}" 2>/dev/null; }
sheets(){ osascript -e 'tell application "System Events" to tell process "Muse" to return count of sheets of (first window whose name is "Muse")'; }
save_open(){ osascript -e 'tell application "System Events" to tell process "Muse" to return exists window "保存"' | grep -q true; }
composer_text(){ print -n "__SENTINEL__" | pbcopy; act selectall; act copy; local t; t=$(pbpaste); [[ "$t" == "__SENTINEL__" ]] && print -n "" || print -rn -- "$t"; }

REQ=$(mktemp /tmp/muse_req.XXXXXX)
{ print "次の日本語の原稿を、自然な日本人の声で読み上げた音声ファイル（mp3）を1つ作ってダウンロードできる形でください。A は女性、B は男性の声にしてください。原稿は言い換えずにそのまま読んでください。ほかの操作（送信や保存など）は不要です。"; print; cat "$SCRIPT_FILE"; } > "$REQ"

CLIP_BAK=$(mktemp /tmp/muse_clip.XXXXXX); pbpaste > "$CLIP_BAK"
MARK=$(mktemp /tmp/muse_mark.XXXXXX)
open -a Muse; sleep 2
wait_idle

# 入力欄 = タイトル「…ファイルを添付」のAXButton。左端クリックは添付ダイアログになるので +229px 右をクリック
pos=($(find_el "ファイルを添付" first))
[[ "${pos[1]:-notfound}" == notfound || ${#pos} -lt 4 ]] && die "入力欄が見つからない（メインチャットを開いてください）"
cx=$(( pos[1] + 229 )); cy=$(( pos[2] + pos[4] / 2 ))
click $cx $cy
(( $(sheets) > 0 )) && { act esc; die "添付ダイアログが開いたため中止"; }
[[ -z "$(composer_text)" ]] || die "入力欄に既存の文字があるため送信しない"
before=$(osascript "$AS_COUNT" "音声スライダー")
pbcopy < "$REQ"; act paste; sleep 1
got=$(composer_text)
[[ "$got" == "$(cat "$REQ")" ]] || die "入力欄の内容が依頼文と一致しないため送信しない"
wait_idle
act right; act enter
t0=$(date +%s); log "送信（音声プレイヤー数 before=$before）"
pbcopy < "$CLIP_BAK"

while :; do
  sleep 20
  n=$(osascript "$AS_COUNT" "音声スライダー")
  (( n > before )) && break
  (( $(date +%s) - t0 > WAIT_SEC )) && die "待ち時間内に音声が届かなかった"
done
log "音声が届いた（$(( $(date +%s) - t0 ))秒）"
sleep 5
wait_idle
op=($(find_el "その他のオプション" last AXPopUpButton)); [[ "${op[1]:-notfound}" == notfound ]] && die "その他のオプションが見つからない"
click $(( op[1] + op[3] / 2 )) $(( op[2] + op[4] / 2 ))
mi=($(find_el "ダウンロード" first AXMenuItem)); [[ "${mi[1]:-notfound}" == notfound ]] && { act esc; die "メニューにダウンロードがない"; }
click $(( mi[1] + mi[3] / 2 )) $(( mi[2] + mi[4] / 2 ))
sleep 2
save_open || die "保存ダイアログが出ない"
act cmdoptl; sleep 1.2; act enter; sleep 2
if save_open; then act esc; act esc; die "保存ダイアログが閉じない（同名ファイルの置き換え確認かも）。置き換えずキャンセルした"; fi
for i in {1..15}; do
  f=$(find "$HOME/Downloads" -maxdepth 1 -type f -newer "$MARK" \( -name '*.mp3' -o -name '*.zip' -o -name '*.wav' -o -name '*.m4a' \) | head -1)
  [[ -n "$f" ]] && { print -r -- "$f"; exit 0; }
  sleep 2
done
die "~/Downloads に新しいファイルが見つからない"
