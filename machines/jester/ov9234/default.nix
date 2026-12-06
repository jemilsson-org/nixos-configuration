# Out-of-tree OmniVision OV9234 IR sensor module (port of mainline ov9734).
{ lib, stdenv, kernel, kernelModuleMakeFlags }:

stdenv.mkDerivation {
  pname = "ov9234";
  version = "0.1-${kernel.version}";

  src = ./.;

  hardeningDisable = [ "pic" ];
  nativeBuildInputs = kernel.moduleBuildDependencies;
  makeFlags = kernelModuleMakeFlags ++ [
    "-C"
    "${kernel.dev}/lib/modules/${kernel.modDirVersion}/build"
    "INSTALL_MOD_PATH=${placeholder "out"}"
    "INSTALL_MOD_DIR=extra"
  ];

  preBuild = ''
    makeFlagsArray+=("M=$PWD")
  '';

  buildTargets = [ "modules" ];
  installTargets = [ "modules_install" ];

  meta = {
    description = "OmniVision OV9234 mono/IR camera sensor driver";
    license = lib.licenses.gpl2Only;
    platforms = [ "x86_64-linux" ];
  };
}
