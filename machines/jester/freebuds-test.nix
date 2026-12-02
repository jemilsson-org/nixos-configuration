{ runCommand, python3 }:

# Hermetic test of freebuds-waybar.py against a loopback mock of freebuds-app --daemon.
runCommand "freebuds-test"
  { nativeBuildInputs = [ python3 ]; }
  ''
    cp ${./freebuds-waybar.py} freebuds-waybar.py
    cp ${./freebuds-test.py} freebuds-test.py
    python3 freebuds-test.py
    touch $out
  ''
