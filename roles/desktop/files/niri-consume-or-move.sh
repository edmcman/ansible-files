dir=$1
# No window is_focused while the overview is open, but workspaces keep their active window.
active=$(niri msg --json workspaces | jq '.[] | select(.is_focused).active_window_id') || exit
action=$(niri msg --json windows | jq -r --arg dir "$dir" --argjson active "$active" '
    (map(select(.id == $active))[0]) as $win
    | $win.layout.pos_in_scrolling_layout as $pos
    | [.[] | select(.workspace_id == $win.workspace_id) | .layout.pos_in_scrolling_layout // empty | .[0]] as $cols
    | if $pos != null
        and $pos[0] == (if $dir == "left" then 1 else ($cols | max) end)
        and ($cols | map(select(. == $pos[0])) | length) == 1
      then "move-column-to-monitor-\($dir)"
      else "consume-or-expel-window-\($dir)"
      end') || exit
exec niri msg action "$action"
