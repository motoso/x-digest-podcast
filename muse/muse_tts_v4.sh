#!/bin/zsh
# muse_tts_v4.sh — MacのMuseアプリに依頼文ファイルをそのまま送り、返ってきた音声を ~/Downloads に保存する
# 使い方: muse_tts_v4.sh <依頼文ファイル（先頭の指示＋台本）> [生成待ち秒数(既定1200)] [必要な無操作秒数(既定180)]
# 成功時: 保存したファイルのフルパスを標準出力に1行。失敗時 exit 1（理由は標準エラーとログ）。
# v4: 実行中は caffeinate でディスプレイスリープ（→画面ロック）を防ぐ。ロック中は操作せず待つ。
#     --download-last で送信せず最後の音声メッセージだけダウンロードする。
# 使い方(ダウンロードのみ): muse_tts_v4.sh --download-last
# v3: 入力欄を2回クリック（背面から前面化した直後の1回目はフォーカスが入らないことがある）。
# v1からの修正: Museが背面・最小化・非表示・ウィンドウなしでも、起動→reopen→最小化解除→前面化してから探す。
#   「Muse」という名前のウィンドウがなければウィンドウ1を対象。入力欄が見つからなければ再試行し、
#   「メインチャットに戻る」があれば押してメインチャットを表示。画面ロック中は中止。入力欄のクリック位置を幅に比例させた。
# 安全策: 削除・移動・上書きはしない。作るのは mktemp の /tmp 新規ファイルだけ。
#   キー入力・クリックの直前に毎回 Muse を前面にして frontmost を確認。ユーザー操作中は待つ。
#   入力欄が空でない／貼った内容が依頼文と一致しないなら送信しない。保存で置き換え確認が出たらキャンセル。
set -u
export LANG=ja_JP.UTF-8 LC_ALL=ja_JP.UTF-8
norm(){ tr -d '[:space:]'; }
MODE=send; if [[ "$1" == "--download-last" ]]; then MODE=download; REQ=/dev/null; shift; set -- /dev/null "$@"; fi
REQ="$1"; WAIT_SEC="${2:-1200}"; NEED_IDLE="${3:-180}"
DIR="$HOME/muse-automation"; CLICK="$DIR/muse_click"
LOG=$(mktemp /tmp/muse_tts_v4_log.XXXXXX)
log(){ print -u2 "[muse_tts_v4 $(date +%H:%M:%S)] $*"; print "[$(date +%H:%M:%S)] $*" >> "$LOG"; }
die(){ log "ERROR: $*"; [[ -n "${CLIP_BAK:-}" ]] && pbcopy < "$CLIP_BAK"; log "log: $LOG"; exit 1; }
[[ $MODE == download || -f "$REQ" ]] || die "依頼文がない: $REQ"
[[ -x "$CLICK" ]] || die "$CLICK がない（swiftc -O click.swift -o muse_click）"

idle_sec(){ ioreg -c IOHIDSystem | awk '/HIDIdleTime/ {print int($NF/1000000000); exit}'; }
wait_idle(){ local n=0; while (( $(idle_sec) < NEED_IDLE )); do (( n++ > 120 )) && die "ユーザー操作が続くため中止"; log "ユーザー操作中のため待機（idle=$(idle_sec)s）"; sleep 30; done; }
wait_unlocked(){ local n=0; while screen_locked; do (( n++ > 240 )) && die "画面ロックが解除されないため中止"; log "画面ロック中のため待機"; sleep 30; done; }
screen_locked(){ ioreg -n Root -d1 | grep -q '"CGSSessionScreenIsLocked"=Yes'; }

WINFN='
on getWin()
  tell application "System Events"
    tell process "Muse"
      try
        return (first window whose name is "Muse")
      end try
      return window 1
    end tell
  end tell
end getWin
'
AS_FIND=$(mktemp /tmp/muse_find.XXXXXX)
{ print -r -- "$WINFN"; cat <<'EOF'
on run argv
set target to item 1 of argv
set which to item 2 of argv
set roleFilter to item 3 of argv
set act to "info"
if (count of argv) > 3 then set act to item 4 of argv
set w to my getWin()
tell application "System Events"
  set ec to entire contents of w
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
  if act is "press" then
    perform action "AXPress" of e
    return "pressed"
  end if
  set p to position of e
  set z to size of e
  return ((item 1 of p) as text) & " " & ((item 2 of p) as text) & " " & ((item 1 of z) as text) & " " & ((item 2 of z) as text)
end tell
end run
EOF
} > "$AS_FIND"
AS_COUNT=$(mktemp /tmp/muse_count.XXXXXX)
{ print -r -- "$WINFN"; cat <<'EOF'
on run argv
set target to item 1 of argv
set n to 0
set w to my getWin()
tell application "System Events"
  repeat with e in (entire contents of w)
    try
      if ((description of e) as text) contains target then set n to n + 1
    end try
  end repeat
end tell
return n
end run
EOF
} > "$AS_COUNT"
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
AS_WIN=$(mktemp /tmp/muse_win.XXXXXX)
cat > "$AS_WIN" <<'EOF'
tell application "Muse"
  reopen
  activate
end tell
delay 1.5
tell application "System Events"
  tell process "Muse"
    set visible to true
    repeat with w in windows
      try
        if value of attribute "AXMinimized" of w is true then set value of attribute "AXMinimized" of w to false
      end try
    end repeat
    delay 1
    set out to "front=" & frontmost & " nwin=" & (count of windows)
    repeat with w in windows
      try
        set out to out & " [" & (name of w) & " " & (subrole of w) & "]"
      end try
    end repeat
    return out
  end tell
end tell
EOF
act(){ local r; r=$(osascript "$AS_ACT" "$@" 2>&1); [[ "$r" == OK* ]] || die "操作 $1 失敗/Museが前面でない: $r"; }
click(){ act none; "$CLICK" "$1" "$2" >/dev/null; sleep 0.8; }
find_el(){ osascript "$AS_FIND" "$1" "${2:-last}" "${3:-any}" "${4:-info}" 2>>"$LOG"; }
win_spec='(first window whose name is "Muse")'
sheets(){ osascript -e 'tell application "System Events" to tell process "Muse"
try
return count of sheets of (first window whose name is "Muse")
end try
return count of sheets of window 1
end tell'; }
save_open(){ osascript -e 'tell application "System Events" to tell process "Muse" to return exists window "保存"' | grep -q true; }
composer_text(){ print -n "__SENTINEL__" | pbcopy; act selectall; act copy; local t; t=$(pbpaste); [[ "$t" == "__SENTINEL__" ]] && print -n "" || print -rn -- "$t"; }
ensure_window(){
  pgrep -x Muse >/dev/null || { log "Museが起動していないので起動"; open -a Muse; sleep 8; }
  open -a Muse; sleep 1
  log "ウィンドウ状態: $(osascript "$AS_WIN" 2>&1)"
}

CLIP_BAK=$(mktemp /tmp/muse_clip.XXXXXX); pbpaste > "$CLIP_BAK"
MARK=$(mktemp /tmp/muse_mark.XXXXXX)
caffeinate -dimsu -w $ >/dev/null 2>&1 &
wait_idle
screen_locked && die "画面がロックされているため操作できない（Museのウィンドウが取得できない）"
ensure_window

if [[ $MODE == send ]]; then
pos=()
for try in 1 2 3 4 5 6; do
  pos=($(find_el "ファイルを添付" first AXButton))
  [[ ${#pos} -ge 4 && "${pos[1]}" != notfound ]] && break
  log "入力欄が見つからない（$try回目）"
  if [[ "$(find_el "メインチャットに戻る" first any press)" == pressed ]]; then log "メインチャットに戻るを押した"; fi
  sleep 3; ensure_window
done
[[ ${#pos} -ge 4 && "${pos[1]}" != notfound ]] || die "入力欄が見つからない（Museの画面を確認してください）"
log "入力欄: $pos"
cx=$(( pos[1] + pos[3] * 45 / 100 )); cy=$(( pos[2] + pos[4] / 2 ))
wait_idle
click $cx $cy
sleep 1
click $cx $cy  # 1回目はウィンドウをキーにするだけで入力欄にフォーカスしないことがあるため2回
(( $(sheets) > 0 )) && { act esc; die "添付ダイアログが開いたため中止"; }
ct=$(composer_text); [[ -z "$ct" ]] || die "入力欄に既存の文字があるため送信しない（先頭: $(print -rn -- "$ct" | head -c 120)）"
before=$(osascript "$AS_COUNT" "音声スライダー")
pbcopy < "$REQ"; act paste; sleep 1.5
got=$(composer_text)
[[ "$(print -rn -- "$got" | norm)" == "$(norm < "$REQ")" ]] || die "入力欄の内容が依頼文と一致しないため送信しない（$(print -rn -- "$got" | wc -m)字）"
wait_idle
act right; act enter
t0=$(date +%s); log "送信（音声プレイヤー数 before=$before）"
pbcopy < "$CLIP_BAK"

while :; do
  sleep 30
  if screen_locked; then log "画面ロック中（待機）"; (( $(date +%s) - t0 > WAIT_SEC )) && die "待ち時間切れ（画面ロック中）"; continue; fi
  n=$(osascript "$AS_COUNT" "音声スライダー" 2>>"$LOG"); [[ "$n" == <-> ]] || { ensure_window; continue; }
  (( n > before )) && break
  (( $(date +%s) - t0 > WAIT_SEC )) && die "待ち時間内に音声が届かなかった"
done
log "音声が届いた（$(( $(date +%s) - t0 ))秒）"
sleep 10
fi
wait_unlocked
ensure_window
wait_idle
op=($(find_el "その他のオプション" last AXPopUpButton)); [[ "${op[1]:-notfound}" == notfound ]] && die "その他のオプションが見つからない"
click $(( op[1] + op[3] / 2 )) $(( op[2] + op[4] / 2 ))
mi=($(find_el "ダウンロード" first AXMenuItem)); [[ "${mi[1]:-notfound}" == notfound ]] && { act esc; die "メニューにダウンロードがない"; }
click $(( mi[1] + mi[3] / 2 )) $(( mi[2] + mi[4] / 2 ))
sleep 2
save_open || die "保存ダイアログが出ない"
act cmdoptl; sleep 1.2; act enter; sleep 2
if save_open; then act esc; act esc; die "保存ダイアログが閉じない（同名ファイルの置き換え確認かも）。置き換えずキャンセルした"; fi
for i in {1..30}; do
  f=$(find "$HOME/Downloads" -maxdepth 1 -type f -newer "$MARK" \( -name '*.mp3' -o -name '*.zip' -o -name '*.wav' -o -name '*.m4a' \) | head -1)
  [[ -n "$f" ]] && { log "保存: $f"; print -r -- "$f"; exit 0; }
  sleep 2
done
die "~/Downloads に新しいファイルが見つからない"
