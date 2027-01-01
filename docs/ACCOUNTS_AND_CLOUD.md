# Semesterly accounts and cloud setup

## Using this version

Password accounts use local storage. Google accounts use Supabase when the cloud planner setup below is enabled.

1. On your own computer, open Semesterly and choose **Log in**. On narrow screens, tap the person icon or go to **Settings → Manage local account**.
2. Choose **Create account**, enter a username and a unique passphrase of at least 15 characters, and confirm it. Use a password manager. This version has no email recovery.
3. The first person to register must confirm ownership of the existing planner. Create that account yourself before sharing this computer. Until then, anyone who can open the app can use the original planner.
4. Use **Account → Log out** before another student uses the browser. They can create a separate account on the welcome screen. Their plan starts empty. Sign back in to return to your own plan.

The app uses a separate folder for each additional student. The original plan stays where it was. Usernames are local identifiers. No email address, phone number or university ID is required. The app stores a random salt and a scrypt password verifier. Login creates a 12-hour browser cookie. The registry stores a digest of that session token. Logout revokes the session. See the OWASP guides on [password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [sessions](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

Login controls access through the app. A person with filesystem access can still read the databases and documents. Use a private Windows account, screen lock, restricted file permissions and encrypted storage. Downloaded copies can stay in Downloads after logout.

## What is saved

**Supabase connection check.** In Settings, choose **Account and storage → Check connection**. This sends a read-only request for the project's public authentication settings with the publishable key configured in the project root `.env`. Supabase receives the request and ordinary connection metadata such as IP address. The check never sends local passwords, account cookies, planner rows or uploads. It verifies API connectivity only. Cloud planner access uses a separate server key. See Cloud planners below.

| Data | Location and purpose |
| --- | --- |
| Usernames, password verifiers, account folder mapping, sessions and login attempt times | `web/data/accounts.db` |
| Subjects, original class periods, holidays, assignments, work sessions, exams, reminders, focus records, topics, notes, links, course lists, settings and undo history | First planner in `web/data/semesterly.db`. Additional planners in `web/data/profiles/<random-id>/semesterly.db` |
| Uploaded study documents | The corresponding planner's `files/` directory. The database links resources to files. |
| Timetable image | Processed in memory. Choosing the online picture reader sends a prepared image through OpenRouter to an AI provider. Crop identifiers before sending. Manual entry avoids that transfer. Only confirmed classes are saved in the planner. Check the [provider data policies](https://openrouter.ai/docs/guides/privacy/data-collection) before using real student images. |

Undo can retain older text and file references. A removed upload may remain on disk until it is outside undo history and file cleanup runs. Deleting an item does not erase existing backup copies.

**Back up privately.** Stop Semesterly before copying the entire `web/data` folder, including account records, subfolders and any SQLite sidecar files. Keep the backup encrypted and separate from the project. Test restoration in an isolated folder with a copy. A restored registry can contain sessions, so revoke them before reopening access. Never commit the data directory, database exports, backups, personal screenshots or secrets to GitHub.

## Google sign-in on this computer

Open http://localhost:8000 and choose Log in, then Continue with Google.
The first account can claim the existing planner after confirmation. Choose
carefully. Later accounts start empty. A local password account is separate
and cannot unlock a Google account. Google sign-in needs internet access.

The Google Identity Services button loads when the login panel opens. Google
handles account selection. Semesterly verifies the ID token, records the
Google subject ID and verified email locally, and issues a local session.
Google accounts use the cloud planner when the Supabase server key is configured.

For a new installation set GOOGLE_CLIENT_ID in the root .env to the public
web client ID. Register http://localhost, http://localhost:8000 and http://127.0.0.1:8000 as
JavaScript origins in Google Auth Platform. No client secret is needed.

## Cloud planners

Apply `supabase/migrations/202612310001_planners.sql` in the project's SQL
Editor. Set `SUPABASE_SECRET_KEY` to a Supabase server-side secret key in the
server environment or the ignored root `.env`. Keep it out of client code.
The FastAPI server verifies Google sign-in and keeps one planner per Google
account ID. The browser cannot read the planner table directly.

The first successful planner request imports the signed-in account's local
planner if it has no cloud copy. An existing cloud copy takes precedence.
Concurrent edits use a revision check. Refresh and retry if another device
saved first. Planner records include timetables, assignments, sessions, breaks,
settings and notes. Uploaded file bytes live on the Semesterly server.

For access from student devices, set `SEMESTERLY_PUBLIC_ORIGIN` to the exact
HTTPS origin and add it to the Google web client's authorized JavaScript
origins. Set `SEMESTERLY_SESSION_SECRET` to a randomly generated server secret
of at least 32 characters. Keep it consistent across instances. On a
serverless host, point `SEMESTERLY_DATA` at a writable temporary directory.
Use the same Supabase project for local import and the hosted app. Apply
`supabase/migrations/202612310002_files.sql` before using hosted uploads.
Hosted uploads support documents up to 4 MB. Files uploaded through a local
installation need to be uploaded again on the hosted app.
