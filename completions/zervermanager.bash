# Tab completion for the zervermanager command.
_zervermanager() {
    local cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD-1]} words=""
    case $prev in
        zervermanager) words="share nfs storage minecraft dkim status backup cert app security health doctor snapshot audit safe-mode passwd version --dry-run --listen" ;;
        app)           words="list install update backup remove" ;;
        install|update|remove) words="uptime-kuma gitea vaultwarden nextcloud jellyfin postgres" ;;
        backup)        words="list restore uptime-kuma gitea vaultwarden nextcloud jellyfin postgres" ;;
        snapshot)      words="list create diff restore" ;;
        minecraft)     words="list create start stop restart command" ;;
        safe-mode)     words="on off" ;;
        cert)          words="renew" ;;
    esac
    mapfile -t COMPREPLY < <(compgen -W "$words" -- "$cur")
}
complete -F _zervermanager zervermanager
