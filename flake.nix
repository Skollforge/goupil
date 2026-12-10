# =============================================================================
#  flake.nix — Goupil : Claude Code pilote Firefox
#
#  Sorties :
#    packages.<système>.pont       le pont MCP (commande « goupil »)
#    packages.<système>.extension  l'extension non signée (.xpi, pour tests)
#    nixosModules.default          commande « goupil » + déclaration du pont à Firefox
#    devShells.<système>.default   tout ce qu'il faut pour les tests :
#                                    nix develop -c tests/lancer.sh
# =============================================================================
{
  description = "Goupil — let Claude drive your everyday Firefox (native messaging + MCP stdio bridge)";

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

      # Python (bibliothèque standard seule), Firefox, web-ext, curl
      devShells = pourChaque (pkgs: {
        default = pkgs.mkShell {
          packages = [
            pkgs.python3   # le pont et les tests n'utilisent que la bibliothèque standard
            pkgs.firefox
            pkgs.web-ext
            pkgs.curl
          ];
        };
      });

      nixosModules.default = import ./nixos/module.nix self;
    };
}
