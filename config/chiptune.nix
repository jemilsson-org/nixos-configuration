# Install the chiptune player and the privileged pcbeep device helper.
{ config, lib, pkgs, ... }:
{
  environment.systemPackages = [ pkgs.chiptune ];

  # Opening /dev/snd/hwC0D0 needs CAP_SYS_RAWIO (kernel hwdep check); pcbeep
  # drops every capability right after the open, so the wrapper only gates it.
  security.wrappers.pcbeep = {
    source = "${pkgs.chiptune}/bin/pcbeep";
    capabilities = "cap_sys_rawio+ep";
    owner = "root";
    group = "users";
    permissions = "u+rx,g+x";
  };
}
