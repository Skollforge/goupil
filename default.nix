# =============================================================================
#  default.nix — paquets Nix de Goupil
#
#  pont      : la commande « goupil » (Python, bibliothèque standard seule)
#              + le manifeste d'hôte natif pour Firefox, dans
#              lib/mozilla/native-messaging-hosts/goupil.json : à donner à
#              programs.firefox.nativeMessagingHosts.packages (NixOS)
#  extension : l'extension NON signée, empaquetée en .xpi (tests uniquement :
#              Firefox « release » exige un .xpi signé par Mozilla, voir README)
# =============================================================================
{ pkgs ? import <nixpkgs> { } }:

let
  commande = pkgs.writers.writePython3Bin "goupil" {
    # Vérification de style (flake8) : lignes longues autorisées (descriptions
    # des outils pour Claude) ; E265 : le shebang devient la ligne 2
    flakeIgnore = [ "E501" "E265" ];
  } (builtins.readFile ./pont/goupil.py);
in
{
  pont = pkgs.runCommand "goupil-${(builtins.fromJSON (builtins.readFile ./extension/manifest.json)).version}" { } ''
    mkdir -p $out/bin $out/lib/mozilla/native-messaging-hosts
    ln -s ${commande}/bin/goupil $out/bin/goupil
    # Firefox lance ce lanceur ; « hote » choisit le rôle du pont
    cat > $out/bin/goupil-hote <<FIN
    #!${pkgs.runtimeShell}
    exec ${commande}/bin/goupil hote "\$@"
    FIN
    chmod +x $out/bin/goupil-hote
    cat > $out/lib/mozilla/native-messaging-hosts/goupil.json <<FIN
    {
      "name": "goupil",
      "description": "Goupil : pont entre Claude et Firefox",
      "path": "$out/bin/goupil-hote",
      "type": "stdio",
      "allowed_extensions": ["goupil@skollforge.github.io"]
    }
    FIN
  '';

  extension = pkgs.runCommand "goupil-extension.xpi" { nativeBuildInputs = [ pkgs.zip ]; } ''
    cd ${./extension}
    # -X : pas d'attributs de fichier Unix ; -r : récursif
    zip -X -r $out .
  '';
}
