{ config, ... }:
{

boot = {
  # kvm-intel / kvm-amd are already detected per-host in hardware-configuration.nix;
  # forcing both here makes systemd-modules-load fail on Intel or AMD machines.
  binfmt.emulatedSystems = [ "aarch64-linux" ];
};
virtualisation = {
 kvmgt = {
   enable = false;  # GVT-g is incompatible with xe driver, causes freeze on s2idle resume
 };
 libvirtd = {
   enable = true;
 };
};

}
