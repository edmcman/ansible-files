dir=$1
action=$(niri msg --json windows | jq -r --arg dir "$dir" '
    (map(select(.is_focused))[0].layout.pos_in_scrolling_layout // null) as $pos
    | (map(select(.is_focused))[0].workspace_id) as $ws
    | [.[] | select(.workspace_id == $ws) | .layout.pos_in_scrolling_layout // empty | .[0]] as $cols
    | if $pos != null
        and $pos[0] == (if $dir == "left" then 1 else ($cols | max) end)
        and ($cols | map(select(. == $pos[0])) | length) == 1
      then "move-column-to-monitor-\($dir)"
      else "consume-or-expel-window-\($dir)"
      end') || exit
exec niri msg action "$action"
