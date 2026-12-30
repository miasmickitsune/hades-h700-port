# Legacy experiment migration

Only for the original H700 experiment already set up with the earlier test launcher, config, and private runtime caches. This path was confirmed to work on the physical RG35XX Pro. Do not run it on an already finalized installation or a new untouched loader.

1. Copy `finalize_hades.py` to `/storage/roms/ports/` and close Hades.
2. From a ROCKNIX root SSH session:

   ```bash
   cd /storage/roms/ports
   python3 finalize_hades.py
   python3 finalize_hades.py --apply
   ```

3. Launch Hades from Ports. Confirm gameplay and Select + Start exit.
4. On success:

   ```bash
   python3 finalize_hades.py --purge && rm -f finalize_hades.py
   ```

   If it fails, do not purge; use `python3 finalize_hades.py --rollback`.

New installations use the guided installer described in the README instead.
