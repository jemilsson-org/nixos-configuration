{ lib, python3, stdenv }:

stdenv.mkDerivation {
  pname = "chiptune";
  version = "0.1.0";

  src = ./.;

  # python3 here so patchShebangs rewrites chiptune's #!/usr/bin/env python3 to
  # the store interpreter; the check sandbox has no python3 on PATH.
  nativeBuildInputs = [ stdenv.cc python3 ];

  buildPhase = ''
    runHook preBuild
    $CC -Wall -Wextra -O2 -o pcbeep pcbeep.c
    runHook postBuild
  '';

  # No installCheckPhase here: the golden-trace test lives in the flake's
  # checks.x86_64-linux.chiptune, which drives the built binaries directly.
  installPhase = ''
    runHook preInstall
    install -Dm755 pcbeep $out/bin/pcbeep
    install -Dm755 chiptune $out/bin/chiptune
    patchShebangs $out/bin/chiptune
    cp -r share $out/share
    runHook postInstall
  '';

  meta = {
    description = "ABC chiptune player for the Realtek ALC287 PC-beep generator";
    license = lib.licenses.mit;
    platforms = lib.platforms.linux;
    mainProgram = "chiptune";
  };
}
