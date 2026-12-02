# =============================================================================
#  nixos/module.nix — service du pont Goupil (systemd UTILISATEUR)
#
#  Le pont écoute sur 127.0.0.1 uniquement :
#    http://127.0.0.1:<port>/mcp  ← Claude Code
#    ws://127.0.0.1:<port>/ws     ← extension Firefox
#
#  Le serveur MCP s'enregistre ensuite une fois pour toutes dans Claude Code :
#    claude mcp add --transport http --scope user firefox http://127.0.0.1:47615/mcp
#
#  Diagnostic : systemctl --user status goupil
#               curl -s 127.0.0.1:47615/etat   (extension connectée ?)
# =============================================================================
self:
{ config, lib, pkgs, ... }:

let
  cfg = config.services.goupil;
in
{
  options.services.goupil = {
    enable = lib.mkEnableOption "Goupil, le pont MCP entre Claude Code et Firefox";

    port = lib.mkOption {
      type = lib.types.port;
      default = 47615;
      description = "Port local du pont (le même que dans les options de l'extension).";
    };

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.pont;
      defaultText = lib.literalExpression "goupil.packages.\${system}.pont";
      description = "Paquet du pont.";
    };
  };

  config = lib.mkIf cfg.enable {
    # Démarre avec la session de chaque utilisateur, redémarre s'il plante
    systemd.user.services.goupil = {
      description = "Goupil : pont MCP entre Claude Code et Firefox";
      wantedBy = [ "default.target" ];
      serviceConfig = {
        ExecStart = "${cfg.package}/bin/goupil --port ${toString cfg.port}";
        Restart = "on-failure";
        RestartSec = 3;

        # Durcissement : le pont n'a besoin que du réseau local, d'aucun fichier
        NoNewPrivileges = true;
        ProtectSystem = "strict";        # système en lecture seule
        ProtectHome = "read-only";       # home en lecture seule
        PrivateTmp = true;
        RestrictAddressFamilies = [ "AF_INET" "AF_INET6" "AF_UNIX" ];
        LockPersonality = true;
        RestrictRealtime = true;
        SystemCallArchitectures = "native";
        MemoryMax = "512M";              # garde-fou (captures d'écran en mémoire)
      };
    };
  };
}
