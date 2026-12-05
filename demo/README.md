# Demo video pipeline

Scene-setting shots are generated with **Gemini Omni 1.2 Flash** (`gemini-omni-1.2-flash`) on **Vertex AI** through the
Interactions API (`POST https://aiplatform.googleapis.com/v1beta1/projects/PROJECT/locations/global/interactions`, async
with `background: true`, polled until `status` is `completed`; each clip is written to Cloud Storage). Everything that shows
the app working is a real screen recording. See `storyboard.md` for the shot list and what to record.

## Run it in Cloud Shell (on the account whose project pays)

```bash
git clone https://github.com/sarthak2003-modi/defectlah && cd defectlah   # or: cd defectlah && git pull
bash demo/run.sh YOUR_PROJECT_ID                                   # generates the 7 story clips (48 s of video), checks them
bash demo/see.sh                                                   # then Web preview, port 8080, to look at contact sheets
bash demo/hl.sh YOUR_PROJECT_ID                                    # Gemini 4 highlights on the defect shots + a draft cut
python3 demo/make_video.py --project YOUR_PROJECT_ID --only 015_crack --redo   # regenerate one clip after fixing its prompt
```

**Record the app footage only after the final Live model is deployed** (the voice-model upgrade is pending): every voice heard
in the app footage must come from the deployed app as it will be judged.

Then drop your screen recordings into `demo/screen/` (Cloud Shell editor: right-click the folder → Upload) using the file
names in `storyboard.md`, and merge:

```bash
python3 demo/make_video.py --merge-only          # → demo/out/defectlah-demo.mp4, 1920x1080, 30 fps, prints the duration
cloudshell download demo/out/defectlah-demo.mp4  # downloads it to your computer
```

Cost: Gemini Omni 1.2 Flash is listed from about US$0.07 per second at 720p, so the 7 clips cost roughly US$3.50, plus three Gemini 4 Hydrogen calls for the highlights.
The script makes `gs://PROJECT-defectlah-demo` if you do not pass `--bucket`.
