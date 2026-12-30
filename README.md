# Mistral Vibe ACP for Hermes Agent

Unofficial community plugin: a Hermes Agent model provider through the local Mistral Vibe CLI, 3.2.7 or later (ACP). Not affiliated with Mistral AI or Nous Research.

Sign in once with your Mistral account, then pick a Mistral model in Hermes. You keep Hermes' tools, approvals and live replies, and Mistral answers.

**You need:** Hermes Agent 1.0.7 or later, Mistral Vibe 3.2.7 or later (tested up to 3.2.9, installed below), Python 3.12 and a Mistral account.

## Quick setup: let Hermes do it

Paste this prompt into a Hermes conversation that already works with another model:

```text
Set up the Mistral Vibe provider for Hermes Agent from https://github.com/adrione/hermes-mistral-vibe. Keep my default model, and tell me what you do at each step.

1. Check that Hermes Agent 1.0.7 or later and Python 3.12 are installed. If HERMES_HOME or XDG_DATA_HOME is set, use it in place of ~/.hermes or ~/.local/share below. If the plugin is already installed, or if VIBE_HOME, MISTRAL_ACP_VIBE_HOME or MISTRAL_ACP_VIBE_TOOL_DIR is set, ask me before you go on.

2. Install the plugin:
   hermes plugins install adrione/hermes-mistral-vibe --enable

3. Install Vibe 3.2.9 for the plugin:
   python3.12 -m venv --clear ~/.local/share/hermes-mistral-acp/tools/mistral-vibe
   ~/.local/share/hermes-mistral-acp/tools/mistral-vibe/bin/python -m pip install --require-hashes -r ~/.hermes/plugins/mistral-acp/ci/requirements-vibe-3.2.9.txt

4. Sign in: from ~/.hermes/plugins/mistral-acp, run ./vibe-acp-local --sign-in in the background. Give me the link and the code, and wait while I sign in to Mistral in my browser.

5. Check the setup from the same folder with ./vibe-acp-local --doctor and show me the result.

6. Turn on images:
   hermes config set providers.mistral-acp.models.mistral-5-0-flash.supports_vision true
   hermes config set providers.mistral-acp.models.mistral-large-4-0.supports_vision true

7. Test it:
   hermes -z 'Reply with OK.' --provider mistral-acp -m mistral-5-0-flash

8. Tell me what you installed, how to select a Mistral model and how to undo the setup. Leave Hermes running: if the provider does not show up in /model, tell me and I will restart it myself.
```

## Install by hand

1. Install the plugin:

   ```sh
   hermes plugins install adrione/hermes-mistral-vibe --enable
   ```

2. Install Vibe 3.2.9 in the plugin's own folder. Any other Vibe on your machine stays as it is:

   ```sh
   python3.12 -m venv --clear ~/.local/share/hermes-mistral-acp/tools/mistral-vibe
   ~/.local/share/hermes-mistral-acp/tools/mistral-vibe/bin/python -m pip install --require-hashes \
     -r ~/.hermes/plugins/mistral-acp/ci/requirements-vibe-3.2.9.txt
   ```

3. Sign in. Open the link in a browser on any device and enter the code:

   ```sh
   cd ~/.hermes/plugins/mistral-acp
   ./vibe-acp-local --sign-in
   ```

4. Check the setup:

   ```sh
   ./vibe-acp-local --doctor
   ```

   You should see:

   ```text
   OK   vibe-version: 3.2.9 (validated)
   OK   internals: 22 of 22 present
   OK   sign-in: authenticated (os_keyring)
   ```

## Use it

In Hermes, open `/model`, choose **Mistral Vibe (subscription)** and pick a model. Hermes lists the models your account offers, such as `mistral-5-0-flash` and `mistral-large-4-0`.

From a terminal:

```sh
hermes -z 'Reply with OK.' --provider mistral-acp -m mistral-5-0-flash
```

Set the reasoning effort with `/reasoning`, as for any other model.

A running Hermes finds the plugin by itself. If **Mistral Vibe (subscription)** is not in the list, restart Hermes.

## Send images

Turn images on for the models you use:

```sh
hermes config set providers.mistral-acp.models.mistral-5-0-flash.supports_vision true
hermes config set providers.mistral-acp.models.mistral-large-4-0.supports_vision true
```

Then attach an image in a conversation, or from a terminal:

```sh
hermes chat --provider mistral-acp -m mistral-5-0-flash --image photo.png -q 'What does this image show?'
```

PNG, JPEG and WebP are accepted, up to 10 MiB per image once encoded.

**Browser screenshots** work too. Give the session the `browser` and `terminal` toolsets, and ask the model to print the screenshot path, as in `print(capture_screenshot())`: Hermes then attaches the image.

## Update or remove

```sh
hermes plugins update mistral-acp
```

To remove it, sign out first, from `~/.hermes/plugins/mistral-acp`:

```sh
./vibe-acp-local --sign-out
hermes plugins remove mistral-acp
```

## If something does not work

Run `./vibe-acp-local --doctor` from `~/.hermes/plugins/mistral-acp`. It names the step to redo:

| The doctor says | Do this |
|---|---|
| `FAIL vibe-python` | Install Vibe again (step 2) |
| `FAIL vibe-version` | Install Vibe 3.2.9 (step 2), or update the plugin if your Vibe is newer |
| `FAIL sign-in` | Sign in again (step 3) |

## Good to know

- **Billing:** Mistral does not say which allowance of your plan these calls use. Check your usage page after the first ones. [Details](docs/reference.md#billing-and-the---hermes-native-fallback)
- **Your sign-in** stays on your machine, in files that only your user can read.
- **Tested** on macOS with a Mistral account, and on Linux with automated tests.
- **Everything else** (other folders, timeouts, errors, security, development) is in the [reference](docs/reference.md).

## Credits

Fork of [Thorballer/hermes-mistral-acp](https://github.com/Thorballer/hermes-mistral-acp), MIT license. Image support started as a pull request by [Alan Chen](https://github.com/alanzchen).
