{ runCommand, python3, openfreebudsPkg }:

# Hermetic test of freebuds-waybar.py (loopback mock HTTP/RPC server) and
# patched OpenFreebuds 0.18.1 OfbDriverHuawei6 (no Bluetooth).
runCommand "freebuds-test"
  { nativeBuildInputs = [ python3 ]; }
  ''
    cp ${./freebuds-waybar.py} freebuds-waybar.py
    cp ${./freebuds-test.py} freebuds-test.py
    python3 freebuds-test.py

    # Run driver checks under OpenFreebuds's own wrapped Python environment.
    wrap=${openfreebudsPkg}/bin/.openfreebuds_cmd-wrapped
    ofb_py=$(head -n1 "$wrap" | sed 's/^#!//')
    site_line=$(sed -n '3p' "$wrap")
    TEST_OPENFREEBUDS_DRIVER=1 "$ofb_py" -c "$site_line
import runpy
runpy.run_path('freebuds-test.py', run_name='__main__')
"
    touch $out
  ''
