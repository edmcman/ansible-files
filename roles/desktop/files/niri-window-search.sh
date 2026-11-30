windows=$(niri msg --json windows) || exit
labels=$(printf '%s\n' "$windows" | jq -r '.[] | [.title // "", .app_id // ""] | @tsv') || exit
[ -n "$labels" ] || exit 0
selection=$(printf '%s\n' "$labels" | fuzzel --dmenu --index --prompt='Window: ') || exit 0
case "$selection" in
    ''|*[!0-9]*) exit 0 ;;
esac
id=$(printf '%s\n' "$windows" | jq -er --argjson index "$selection" '.[$index].id') || exit
exec niri msg action focus-window --id "$id"
