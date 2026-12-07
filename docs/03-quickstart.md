# First automation run

1. Enable USB debugging on your Android phone and approve the computer.
2. Start the workbench (from the upstream open-source project) or use the included scripts directly:

```bash
export ADB_SERIAL=<your-device-serial>
python3 tools/uia.py dump            # list on-screen controls
python3 tools/uia.py tap "Settings"  # tap by text
python3 tools/flow.py flows/check-settings.json
```

3. Screenshot and describe:

```bash
python3 tools/vision_check.py shot.png --ask "What page is this?"
```

4. Turn screenshots into a lead sheet:

```bash
python3 tools/leads_extract.py shot.png --out leads.csv
```

## Environment variables

| variable | used by | default |
|---|---|---|
| ADB_SERIAL | uia.py, flow.py | first connected device |
| VISION_URL / VISION_MODEL | vision_check.py, leads_extract.py | none — point at your own OpenAI-compatible vision endpoint |
| GATEWAY_URL / NAS_HOST / GPU_HOST | status_server.py | empty — that probe is skipped |
| WORKBENCH_BASE | workbench.py, estop.sh | http://127.0.0.1:8890 |


## Try it without a vision model

```bash
python3 tools/mock_vision.py --port 8898 &
VISION_URL=http://127.0.0.1:8898/v1/chat/completions VISION_MODEL=mock \
  python3 tools/flow.py flows/check-settings.json
```

It returns canned answers so you can verify the pipeline end to end before plugging in a real model.
