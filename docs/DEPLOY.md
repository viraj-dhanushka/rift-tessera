# Host the public demo

Judges need a working link from submission until **3 February 2027, 15:00 PT**, when judging ends.

**Live since 30 December 2026: https://d3oqk7ys1ojkki.cloudfront.net** (Amazon Lightsail, see below).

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

## Amazon Lightsail (used for the live demo)

A small Ubuntu server runs the app, and CloudFront in front of it gives the `https` link. The server costs $5 a month. CloudFront should be free at this level of use.

`deploy/lightsail.sh` runs once, when the server first starts. It downloads the app from the public GitHub repository, so nothing is sent from your computer. Push to `main` before creating the server.

1. Create the server:

```bash
aws lightsail create-instances --region us-west-2 --instance-names rift-tessera-demo --availability-zone us-west-2a --blueprint-id ubuntu_24_04 --bundle-id nano_3_0 --user-data file://deploy/lightsail.sh
```

2. **Wait until the app opens** at `http://<the server's address>/`, which takes a few minutes. Changing the address earlier cuts off a download and stops the setup.
3. Give the server a fixed address:

```bash
aws lightsail allocate-static-ip --region us-west-2 --static-ip-name rift-tessera-demo-ip
```

```bash
aws lightsail attach-static-ip --region us-west-2 --static-ip-name rift-tessera-demo-ip --instance-name rift-tessera-demo
```

4. In the Lightsail console, under Networking, keep port 80 open and limit SSH to the browser-based client.
5. Create a CloudFront distribution:
   - Origin: the server's public DNS name (`ec2-<address with dashes>.us-west-2.compute.amazonaws.com`), HTTP only, with a 60-second response timeout. Leave the keep-alive timeout at 5 seconds. It must stay below the app's 75 seconds (`--timeout-keep-alive` in `deploy/lightsail.sh`): if the app closes a quiet connection first, a pick or ban can fail with a 502.
   - Viewers: redirect HTTP to HTTPS, and allow all HTTP methods.
   - Policies: `CachingDisabled` and `AllViewer`. The page depends on each visitor's cookie, so nothing may be cached.

If the setup stops, open the browser-based SSH, paste the script into a file on the server and run it with `sudo sh`. It can be repeated. The live server needed a second run for the reason in step 2, so a start-to-finish run on a new server has not been tested yet.

**To put a newer version online**, push it to `main`, open the server's browser-based SSH in the Lightsail console, and run the line below. It sends every visitor back to the start of the demo.

```bash
cd / && sudo -u demo git -C /srv/rift/app pull --ff-only && sudo sh /srv/rift/app/deploy/lightsail.sh
```

**After judging ends**, delete all three parts. The server costs money until it is deleted, and so does a fixed address that is not attached to a server.

1. CloudFront console: disable the distribution, wait until that has finished, then delete it.
2. Delete the server and its fixed address:

```bash
aws lightsail delete-instance --region us-west-2 --instance-name rift-tessera-demo
```

```bash
aws lightsail release-static-ip --region us-west-2 --static-ip-name rift-tessera-demo-ip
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

Measured on a laptop: a first page takes under 0.2 seconds, and new suggestions after a pick take about 0.8 seconds for one visitor. When eight visitors picked at the same moment, the slowest waited 7 seconds, and other pages still opened in under 0.2 seconds. That suits a group of judges, not a crowd.

Measured on the live demo on its first day: pages open in 0.3 to 0.8 seconds, and new suggestions take 2.4 to 3.2 seconds after each pick or ban, steady over 16 in a row. With eight visitors at once the slowest waited 13 seconds, and another page still opened in 0.5 seconds. After a full restart of the server, the demo was back in 24 seconds.

The $5 server may use only a small share of its CPU all the time. It saves up the rest while it is quiet, about 4% an hour, and a new server starts with little saved. If the demo becomes slow, look at "CPU burst capacity" under Metrics in the Lightsail console. The $7 size has a higher share.

## After deploying

1. Open the link in a normal window and in one private window. Make a pick in one, reload the other, and check that it did not change. Two private windows of the same browser usually share cookies, so they count as one visitor.
2. Check that the yellow "Generated sample data" banner shows.
3. Put the link in the README, the GitHub "About" box and the Devpost form.
