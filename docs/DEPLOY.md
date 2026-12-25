# Host the public demo

Judges need a working link from submission until **3 February 2027, 15:00 PT**, when judging ends.

## What the public mode does

`RIFT_PUBLIC=1`, set in the `Dockerfile`:
- always uses generated sample data, even if GRID data is present
- gives each visitor a private copy of the demo, chosen by a random cookie
- shows a "Start again" link in the yellow bar, which gives that visitor a fresh copy
- keeps the 200 most recent visitors, and up to 40 series and plans for each. Uptime checks don't count, because they never send the cookie back
- runs one simulation or file import at a time and lets the rest wait, so pages stay quick when many are asked for at once. It also limits the size of requests and stored notes

Drafts live in the server's memory, so run **one instance with one worker**. A restart puts everyone back at the start of the demo.

## Requirements

- Any host that runs a Docker container. The app listens on `$PORT` (8080 by default).
- One CPU and 512 MB of memory. On a laptop the app used 44 MB at the start, and 52 MB with 200 visitors who each had three plans.
- Keep one instance always on if the plan allows. Otherwise visitors lose their draft when it sleeps.

## What gets uploaded

Never upload the GRID data: its license forbids it. `.gcloudignore` leaves out everything except the files the demo needs, and `.dockerignore` leaves out `data/`. To see the list before you deploy (this uploads nothing):

```bash
gcloud meta list-files-for-upload .
```

## Google Cloud Run

Choose the project yourself: `YOUR_PROJECT` is a placeholder. Hosting may cost money, more so with an instance always on.

```bash
gcloud run deploy rift-tessera --source . --project YOUR_PROJECT --region us-west1 --allow-unauthenticated --min-instances 1 --max-instances 1 --memory 512Mi
```

## Try the public mode locally

```bash
RIFT_PUBLIC=1 .venv/bin/uvicorn app.main:app --port 8080
```

## Speed

Measured on a laptop: a first page takes under 0.2 seconds, and new suggestions after a pick take about 0.8 seconds for one visitor. When eight visitors picked at the same moment, the slowest waited 7 seconds, and other pages still opened in under 0.2 seconds. That suits a group of judges, not a crowd. A small hosted CPU is usually slower than a laptop, so check the wait after a pick once it is live.

## After deploying

1. Open the link in a normal window and in one private window. Make a pick in one, reload the other, and check that it did not change. Two private windows of the same browser usually share cookies, so they count as one visitor.
2. Check that the yellow "Generated sample data" banner shows.
3. Put the link in the README, the GitHub "About" box and the Devpost form.
