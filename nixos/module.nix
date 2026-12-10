# =============================================================================
#  nixos/module.nix — Goupil sous NixOS, de façon déclarative
#
#  services.goupil.enable = true :
#    - met la commande « goupil » dans le PATH ;
#    - déclare le pont à Firefox (programs.firefox.nativeMessagingHosts) :
#      Firefox le lance lui-même quand l'extension démarre.
#  Il reste à l'enregistrer une fois dans Claude Code :
#    claude mcp add --scope user firefox -- goupil mcp
#  puis à cliquer « Autoriser » dans Firefox au premier usage.
#
#  Nécessite programs.firefox.enable = true (Firefox géré par NixOS).
#  Diagnostic : goupil etat
# =============================================================================
self:
{ config, lib, pkgs, ... }:

let
  cfg = config.services.goupil;
in
{
  options.services.goupil = {
    enable = lib.mkEnableOption "Goupil, le pont entre Claude et Firefox";

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.pont;
      defaultText = lib.literalExpression "goupil.packages.\${system}.pont";
      description = "Paquet du pont.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];
    programs.firefox.nativeMessagingHosts.packages = [ cfg.package ];
  };
}
