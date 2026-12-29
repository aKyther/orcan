# Isolated image smoke check

Use only a disposable VM with no existing instances, credentials, games or
host display mounts. Use a fresh Orcan installation from this checkout,
a dedicated empty home and a synthetic workspace. Build the runtime image
there. Run the following checks by hand. Do not reuse a shared instance.

1. Prepare `orcan --instance lab` with the synthetic workspace and a local
   build. In `orcan --instance lab settings`, toggle Virtual Desktop with
   Space, use port 16080 and confirm Save and sync. Check
   `orcan --instance lab up --plan`, then `orcan --instance lab up`.
   Confirm only 127.0.0.1:16080 publishes the desktop. Verify a request
   without credentials gets HTTP 401 and the plugin doctor reports ready.
2. Open the URL from `orcan --instance lab url --desktop` in a private
   browser. Retrieve the password in a private terminal with
   `orcan --instance lab url --desktop --password`. Use username `orcan`.
3. Inside `orcan --instance lab enter`, verify `xdpyinfo` reports 1280x720
   and `glxinfo -B` reports Mesa software rendering. Launch one app with
   `xmessage -center -buttons Close:0 -default Close 'Desktop smoke'`.
   Watch must ignore clicks and Return. In Play drag the title bar and
   switch back to Watch. Reload the page. The same window should remain
   in its new position. Verify Watch again. In Play focus the window and
   press Return. The original process should exit.
4. Reattach and verify the same DISPLAY and XAUTHORITY in a new pane and
   a separate exec. Check that clipboard changes do not cross the browser
   boundary. For a separate throwaway Godot 4 fixture with an available
   Godot binary use `godot --path . --display-driver x11 --rendering-method gl_compatibility --rendering-driver opengl3`.
   Exercise Watch and Play on the same application, then exit it. Measure
   game performance separately on the target GPU laptop.
5. After Supervisor reports RUNNING, in the disposable container identify
   the single Openbox child of the orcan-desktop supervisor program.
   Verify its PID and parent before sending TERM to that child alone.
   Expect the browser to disconnect, doctor to report unavailable,
   no listeners on 5900, 6080 or 6081 and no password or Xauthority files
   under /tmp/orcan-desktop. Confirm the terminal is still usable.
6. Stop the disposable instance, start it again, and verify fresh credentials.
   With a browser connected, stop only this disposable instance and confirm
   the published port closes. Toggle the service off in Settings, confirm
   Save and sync, start with plain up and verify no desktop environment,
   listener or supervisor program. Dispose of the VM.
