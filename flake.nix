# =============================================================================
#  flake.nix — Goupil : Claude Code pilote Firefox
#
#  Sorties :
#    packages.<système>.pont       le pont MCP (commande « goupil »)
#    packages.<système>.extension  l'extension non signée (.xpi, pour tests)
#    nixosModules.default          service systemd utilisateur du pont
# =============================================================================
{
  description = "Goupil — let Claude Code drive your everyday Firefox through a local MCP bridge";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs = { self, nixpkgs }:
    let
      systemes = [ "x86_64-linux" "aarch64-linux" ];
      pourChaque = f: nixpkgs.lib.genAttrs systemes (s: f nixpkgs.legacyPackages.${s});
    in
    {
      packages = pourChaque (pkgs:
        let p = import ./default.nix { inherit pkgs; };
        in p // { default = p.pont; });

      nixosModules.default = import ./nixos/module.nix self;
    };
}
