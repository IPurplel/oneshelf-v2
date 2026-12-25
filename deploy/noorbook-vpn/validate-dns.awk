# Wireproxy uses the system resolver if [Interface] has no DNS servers.
/^[[:space:]]*\[/ {
    interface_section = ($0 ~ /^[[:space:]]*\[Interface\][[:space:]]*([#;].*)?$/)
}
/^[[:space:]]*DNS[[:space:]]*=/ {
    count++
    if (interface_section && $0 ~ /=[[:space:]]*[0-9A-Fa-f:]/) found = 1
}
END { exit !(count == 1 && found) }
