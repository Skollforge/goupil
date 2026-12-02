# =============================================================================
#  default.nix — paquets Nix de Goupil
#
#  pont      : le programme « goupil » (Python, dépendances de nixpkgs)
#  extension : l'extension NON signée, empaquetée en .xpi (tests uniquement :
#              Firefox « release » exige un .xpi signé par Mozilla, voir README)
# =============================================================================
{ pkgs ? import <nixpkgs> { } }:

{
  pont = pkgs.writers.writePython3Bin "goupil" {
    libraries = with pkgs.python3Packages; [ mcp uvicorn starlette websockets ];
    # Vérification de style (flake8) : lignes longues autorisées (descriptions
    # des outils pour Claude)
    flakeIgnore = [ "E501" "E265" ];  # E265 : le shebang du fichier devient la ligne 2
  } (builtins.readFile ./pont/goupil.py);

  extension = pkgs.runCommand "goupil-extension.xpi" { nativeBuildInputs = [ pkgs.zip ]; } ''
    cd ${./extension}
    # -X : pas d'attributs de fichier Unix ; -r : récursif
    zip -X -r $out .
  '';
}
