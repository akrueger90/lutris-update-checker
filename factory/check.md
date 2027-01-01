# How the owner tries a change

Otterdated runs in Decky on the owner's handheld. Every commit of a pull request becomes a trial version there.

1. Wait until the check **factory / trial** has passed.
2. Give the owner this address, with the number of the pull request:

   ```
   github.com/akrueger90/otterdated-lutris-update-checker/releases/download/trial-NUMBER/Otterdated.zip
   ```

   It goes into **Install Plugin from URL** (German: **Plugin von URL installieren**) under **Developer** in Decky's settings. Settings and known games stay. The address remains the same after feedback, so they install from it again.
3. Name the version they should see in Decky's plugin list: `0.0.0-trial.NUMBER.g` and the first seven characters of the commit.
4. Say in two or three lines what to look at.

If a change can't be seen in the plugin, say so, and name what you checked instead.

After the go-live, the owner installs the new version from the address in the README.

# What is different in this repo

- This repo is public, and the shared workflows of the factory only work for private ones. `factory-check.yml`, `factory-release.yml` and `go_live.py` do the same job here and take the same inputs. Changes to the factory's workflows don't arrive by themselves.
- Everything here can be read by anyone: issues, pull requests, comments and trial versions. Keep the owner's private details out.
- The version is set when a change goes live. Don't change the one in `package.json`, as the plugin is built with the new one.
