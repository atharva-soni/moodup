# M∞d Up — BDD Specification (Gherkin Format)

## Feature: Consent Screen

```gherkin
Feature: First-use consent screen
  Students must acknowledge a privacy notice before using the device.

  Scenario: First launch shows consent screen
    Given the app has never been launched before
    And no ".consent_given" flag file exists in the data directory
    When the app starts
    Then the consent screen is displayed
    And the screen shows "Welcome to M∞d Up"
    And the screen shows the privacy notice text from config
    And an "OK" button is visible at the bottom

  Scenario: Accepting consent proceeds to home screen
    Given the consent screen is displayed
    When the student taps the "OK" button
    Then the app transitions to the HOME screen
    And a ".consent_given" flag file is created in the data directory

  Scenario: Subsequent launches skip consent
    Given consent has been previously accepted
    And the ".consent_given" flag file exists
    When the app starts
    Then the HOME screen is displayed immediately
    And the consent screen is not shown

  Scenario: Revoking consent
    Given consent was previously accepted
    When an administrator deletes the ".consent_given" flag file
    And the app is restarted
    Then the consent screen is displayed again
```

## Feature: Zone Selection (Touch UI)

```gherkin
Feature: Mood zone selection
  Students select their mood by tapping a colour zone on a 2x2 grid.

  Scenario: Home screen displays four mood zones
    Given the app is on the HOME screen
    Then four zone tiles are displayed in a 2x2 grid
    And the top-left tile is Red labelled "UPSET"
    And the top-right tile is Blue labelled "HAPPY"
    And the bottom-left tile is Yellow labelled "SAD"
    And the bottom-right tile is Green labelled "CALM"
    And each tile shows a description below its label

  Scenario: Tapping a zone shows emotions
    Given the app is on the HOME screen
    When the student taps the Red zone tile
    Then the app transitions to the EMOTIONS screen
    And four emotion tiles are displayed: "Furious", "Nervous", "Worried", "Angry"
    And the header shows "I feel UPSET..."
    And a "< Back" button is visible in the header

  Scenario: Back button returns to home
    Given the app is on the EMOTIONS screen for the Red zone
    When the student taps the "< Back" button
    Then the app transitions to the HOME screen
    And the selected zone is cleared
```

## Feature: Emotion Selection and Response

```gherkin
Feature: Emotion selection and supportive response
  After selecting a zone, the student picks a specific emotion and receives a response.

  Scenario: Selecting an emotion shows a response
    Given the app is on the EMOTIONS screen for the Blue zone
    When the student taps "Happy"
    Then the app transitions to the RESPONSE screen
    And the header shows "You feel: Happy"
    And a pre-approved supportive response is displayed
    And a countdown timer shows seconds remaining

  Scenario: Response auto-returns to home after timeout
    Given the app is on the RESPONSE screen
    And the "response_display_seconds" config is set to 15
    When 15 seconds elapse without any touch
    Then the app transitions to the HOME screen automatically
    And the vision mood suggestion is reset

  Scenario: Tapping the response screen returns home early
    Given the app is on the RESPONSE screen
    And no bonus content buttons are tapped
    When the student taps anywhere on the screen
    Then the app transitions to the HOME screen immediately
    And the vision mood suggestion is reset

  Scenario: Response is randomly selected from the library
    Given the emotion "happy" has 3 pre-approved responses in responses.json
    When the student selects "Happy" multiple times
    Then the displayed response varies between the available options
```

## Feature: Mood Logging

```gherkin
Feature: Anonymous mood logging
  Each emotion selection is logged anonymously for teacher review.

  Scenario: Emotion selection creates a log entry
    Given the student is on the EMOTIONS screen
    When the student taps an emotion tile
    Then a new row is inserted into the mood_log SQLite table
    And the row contains a Unix timestamp and the zone name
    And the zone count overlay on the HOME screen updates immediately

  Scenario: Log respects log_zone_only privacy setting
    Given "log_zone_only" is set to true in config.json
    When the student selects the emotion "Happy" in the Blue zone
    Then the log entry stores zone as "blue"
    And the log entry stores emotion as NULL

  Scenario: Log stores emotion when log_zone_only is false
    Given "log_zone_only" is set to false in config.json
    When the student selects the emotion "Happy" in the Blue zone
    Then the log entry stores zone as "blue"
    And the log entry stores emotion as "happy"
```

## Feature: Camera Face Detection

```gherkin
Feature: Passive facial expression detection
  The camera detects faces and suggests a mood zone without requiring interaction.

  Background:
    Given the camera is enabled in config.json
    And the vision pipeline has loaded BlazeFace and Face Mesh models
    And the vision background thread is running

  Scenario: Single face detected and scored
    Given one person is facing the camera
    When the vision pipeline processes a frame
    Then a face bounding box is detected by BlazeFace
    And 468 Face Mesh landmarks are extracted
    And energy and comfort scores are computed from geometric features
    And a mood zone is determined from the energy/comfort quadrant
    And the UI shows green "FACE" indicator

  Scenario: No face in frame
    Given no one is in front of the camera
    When the vision pipeline processes a frame
    Then face_detected is set to False
    And the UI shows grey "NO FACE" indicator
    And no zone suggestion is displayed

  Scenario: Multiple faces — largest centered face wins
    Given multiple people are visible to the camera
    When the vision pipeline processes a frame
    Then BlazeFace detects multiple face bounding boxes
    And each detection is scored by: 40% area + 30% center proximity + 30% confidence
    And the highest-scoring face is selected as the primary user
    And only the primary face is processed through Face Mesh

  Scenario: Face detected but landmarks fail
    Given a face is detected by BlazeFace
    But the Face Mesh landmark extraction fails
    Then face_detected is set to False
    And the debug overlay shows an orange bounding box
    And no zone suggestion is displayed

  Scenario: Small faces are filtered out
    Given a face is detected that covers less than 2% of the frame area
    Then the detection is discarded
    And face_detected is set to False
```

## Feature: Mood Suggestion on Home Screen

```gherkin
Feature: Vision-based mood suggestion
  The camera's detected mood is shown as a subtle suggestion on the home screen.

  Scenario: Suggested zone tile pulses
    Given the app is on the HOME screen
    And the camera detects the user's mood as "blue"
    Then the Blue zone tile displays a pulsing glow animation
    And the glow oscillates between brighter and dimmer states
    And a white border pulses on the suggested tile

  Scenario: Suggestion banner appears
    Given "show_suggestion_banner" is true in config.json
    And the camera detects a face with zone "red"
    When the HOME screen is displayed
    Then a semi-transparent banner appears at the bottom of the header
    And the banner text reads "You might be feeling UPSET"
    And the banner colour matches the Red zone
    And the banner pulses gently

  Scenario: No banner when no face detected
    Given the camera does not detect a face
    When the HOME screen is displayed
    Then no suggestion banner is shown
    And no zone tile has a pulsing glow

  Scenario: Banner disabled via config
    Given "show_suggestion_banner" is false in config.json
    And the camera detects a face with zone "blue"
    When the HOME screen is displayed
    Then no suggestion banner is shown
    But the Blue zone tile still pulses
```

## Feature: Mood Reset and Expiry

```gherkin
Feature: Periodic mood suggestion reset
  Mood suggestions expire and reset to prevent stale data.

  Scenario: Mood expires after configurable interval
    Given "mood_reset_seconds" is set to 5 in config.json
    And the camera last detected a face 6 seconds ago
    When the UI reads the vision state
    Then face_detected is False
    And zone is None
    And the suggestion banner disappears
    And the pulsing glow stops

  Scenario: Fresh detection within window is shown
    Given "mood_reset_seconds" is set to 5 in config.json
    And the camera detected a face 2 seconds ago with zone "green"
    When the UI reads the vision state
    Then face_detected is True
    And zone is "green"
    And the Green tile pulses on the HOME screen

  Scenario: Mood resets on emotion selection
    Given the camera suggests zone "blue"
    When the student taps an emotion and reaches the RESPONSE screen
    Then the vision mood is reset
    And when the student returns to HOME, no stale suggestion appears

  Scenario: Mood resets on back navigation
    Given the camera suggests zone "red"
    And the student is on the EMOTIONS screen
    When the student taps "< Back"
    Then the vision mood is reset

  Scenario: Mood resets on response auto-timeout
    Given the student is on the RESPONSE screen
    When the response display timeout expires (8 seconds)
    Then the app returns to HOME
    And the vision mood is reset
```

## Feature: Calm Down Mode

```gherkin
Feature: Automatic Calm Down Mode
  Sustained distress triggers a guided breathing exercise.

  Background:
    Given calm_down is enabled in config.json
    And the camera is enabled and detecting faces

  Scenario: Calm Down triggers after sustained red zone
    Given "red_zone_trigger_seconds" is set to 90
    And the camera continuously detects zone "red" for 90 seconds
    And the student has not touched the screen for 90 seconds
    And the app is on the HOME screen
    Then the app transitions to the CALM_DOWN screen
    And a breathing circle animation is displayed
    And the label alternates between "Breathe in..." and "Breathe out..."
    And a hint reads "Tap anywhere when you feel ready"

  Scenario: Touch exits Calm Down
    Given the app is on the CALM_DOWN screen
    When the student taps anywhere
    Then the app transitions to the HOME screen
    And the vision mood is reset

  Scenario: Auto-exit when mood improves
    Given the app is on the CALM_DOWN screen
    And "auto_exit_seconds" is set to 30
    When the camera detects a non-red zone for 30 consecutive seconds
    Then the app transitions to the HOME screen automatically

  Scenario: Touch resets the red zone timer
    Given the camera has been detecting red zone for 60 seconds
    When the student touches the screen for any reason
    Then the red zone timer resets to zero
    And Calm Down will not trigger until another 90 seconds of uninterrupted red zone

  Scenario: Trigger seconds are clamped to valid range
    Given "red_zone_trigger_seconds" is set to 10 in config.json
    And "red_zone_trigger_min" is 30 and "red_zone_trigger_max" is 180
    When the CalmDownMonitor initializes
    Then the trigger is clamped to 30 seconds
    And a warning is printed to the console

  Scenario: Calm Down does not re-trigger while active
    Given the app is on the CALM_DOWN screen
    And the camera continues to detect red zone
    Then Calm Down does not trigger again
```

## Feature: Debug Overlay (Testing Mode)

```gherkin
Feature: Camera debug overlay for testing
  Testers can enable a picture-in-picture camera view for validation.

  Scenario: Debug overlay shows camera feed
    Given "debug_overlay" is true in config.json
    And the camera is capturing frames
    When the HOME or EMOTIONS screen is displayed
    Then a 160x120 picture-in-picture camera feed appears in the top-right
    And a white border surrounds the overlay
    And the real-time FPS is shown below the overlay

  Scenario: Debug overlay shows face bounding box
    Given debug overlay is enabled
    And a face is detected and scored
    Then a green rectangle is drawn around the detected face
    And the zone, energy, and comfort values are shown above the box

  Scenario: Debug overlay shows failed detection
    Given debug overlay is enabled
    And a face is detected but landmarks fail
    Then an orange rectangle is drawn around the face
    And the label shows "? E:0.00 C:0.00"

  Scenario: Debug overlay shows no face
    Given debug overlay is enabled
    And no face is detected
    Then "No face" is displayed in red text on the overlay

  Scenario: Debug overlay is disabled by default
    Given "debug_overlay" is false in config.json
    Then no camera feed overlay is displayed on any screen

  Scenario: Debug overlay does not appear on Response or CalmDown screens
    Given debug overlay is enabled
    When the app is on the RESPONSE screen
    Then no debug overlay is shown
    When the app is on the CALM_DOWN screen
    Then no debug overlay is shown
```

## Feature: Teacher Dashboard

```gherkin
Feature: Teacher dashboard for mood trends
  Teachers view anonymous mood data via a local web interface.

  Background:
    Given the dashboard is enabled in config.json
    And Flask is running on 127.0.0.1:8080 in a daemon thread

  Scenario: Dashboard shows zone counts
    Given 3 red, 5 blue, 2 yellow, and 4 green check-ins in the last 24 hours
    When a teacher opens http://127.0.0.1:8080
    Then the page shows four colour cards with counts: 3, 5, 2, 4
    And the total check-in count is displayed

  Scenario: Dashboard shows recent check-ins
    Given 10 mood check-ins have been logged
    When a teacher opens the dashboard
    Then a table shows the 10 most recent check-ins
    And each row shows: ID, human-readable timestamp, zone dot + label, emotion or dash

  Scenario: Dashboard API returns JSON
    When a GET request is made to /api/counts
    Then the response is JSON with zone counts for the last 24 hours
    When a GET request is made to /api/recent
    Then the response is JSON with the 50 most recent check-in entries

  Scenario: Dashboard is localhost only
    Given the dashboard host is configured as "127.0.0.1"
    When an external device attempts to connect to port 8080
    Then the connection is refused
```

## Feature: Camera Indicator

```gherkin
Feature: Camera active indicator
  Students always know when the camera is observing them.

  Scenario: Camera indicator shown when camera is active
    Given "show_indicator" is true in config.json
    And the camera is enabled
    When any screen except CONSENT or CALM_DOWN is displayed
    Then a green dot and "CAM" label appear in the top-right corner
    And a "FACE" or "NO FACE" label is shown next to it

  Scenario: Camera indicator hidden when camera is disabled
    Given "camera.enabled" is false in config.json
    Then no camera indicator is displayed on any screen
```

## Feature: Privacy Architecture

```gherkin
Feature: Privacy by design
  The system enforces privacy at the architectural level.

  Scenario: No images are ever stored
    Given the camera is capturing frames
    When a frame is processed by the vision pipeline
    Then the frame is deleted from RAM after inference
    And no frame data is written to disk, database, or network

  Scenario: store_images cannot be overridden
    Given config.json sets "store_images" to true
    When the config module loads the file
    Then "store_images" is forced to false regardless of the file value

  Scenario: No network calls are made
    Given the app is running
    Then no outbound HTTP, HTTPS, or socket connections are initiated
    And the only listening socket is Flask on 127.0.0.1:8080

  Scenario: Debug overlay frames are transient
    Given the debug overlay is enabled
    Then the debug frame is held in RAM only
    And it is replaced every vision loop iteration
    And it is never written to disk
```

## Feature: Configuration

```gherkin
Feature: Runtime configuration via config.json
  All settings are loaded from a single JSON file at startup.

  Scenario: Relative paths are resolved to absolute
    Given config.json has "models_dir": "models"
    When the config module loads
    Then the path is resolved to "/opt/moodup/models"

  Scenario: Config is loaded once as a singleton
    When config.get() is called multiple times
    Then the same config dictionary is returned each time
    And the file is read from disk only once

  Scenario: Config reload refreshes settings
    When config.reload() is called
    Then the config file is re-read from disk
    And the singleton is updated with fresh values

  Scenario: Content file path is resolved
    Given config.json has "content_file": "data/content.json"
    When the config module loads
    Then the path is resolved to "/opt/moodup/data/content.json"
```

## Feature: Text-to-Speech (TTS)

```gherkin
Feature: Offline text-to-speech
  Supportive responses are read aloud using pyttsx3/espeak.

  Background:
    Given "audio.enabled" is true in config.json
    And pyttsx3 is installed with espeak backend

  Scenario: Response is spoken aloud on emotion selection
    Given the student selects an emotion
    When the RESPONSE screen is displayed
    Then the supportive response text is read aloud via TTS
    And the TTS runs in a background thread (UI does not freeze)

  Scenario: Upset/Sad zones speak response plus joke
    Given the student selects an emotion in the Red zone
    When the response is displayed with the appended math joke
    Then TTS reads both the response and the joke sequentially

  Scenario: Fun Fact or Affirmation is spoken when selected
    Given the student is on the RESPONSE screen for a Blue zone emotion
    When the student taps "Fun Fact"
    Then the fun fact text is read aloud via TTS

  Scenario: TTS is non-blocking
    Given TTS is speaking a response
    When a new emotion is selected immediately
    Then the previous speech is cancelled
    And the new response is spoken instead

  Scenario: TTS disabled gracefully
    Given "audio.enabled" is false in config.json
    When the student selects an emotion
    Then no speech is produced
    And the app functions normally without errors
```

## Feature: Emotion-Based Content

```gherkin
Feature: Zone-specific bonus content
  Upset/Sad zones get a math joke; Happy/Calm zones get a choice.

  Background:
    Given content.json contains math jokes, fun facts, and affirmations
    And the ContentLibrary has loaded successfully

  Scenario: Upset zone appends a math joke
    Given the student selects an emotion in the Red zone
    When the RESPONSE screen is displayed
    Then the supportive response is shown at the top
    And a divider line separates the response from the joke
    And a label reads "Here's something to make you smile:"
    And a randomly selected math joke is displayed below

  Scenario: Sad zone also appends a math joke
    Given the student selects an emotion in the Yellow zone
    When the RESPONSE screen is displayed
    Then a math joke is appended below the response

  Scenario: Happy zone shows Fun Fact and Affirmation buttons
    Given the student selects an emotion in the Blue zone
    When the RESPONSE screen is displayed
    Then the supportive response is shown at the top
    And two buttons appear below: "Fun Fact" (blue) and "Affirmation" (green)

  Scenario: Tapping Fun Fact shows a fun fact
    Given the student is on the RESPONSE screen with bonus buttons
    When the student taps "Fun Fact"
    Then the buttons are replaced with a fun fact
    And the response timer resets to give more reading time
    And the fun fact is read aloud via TTS

  Scenario: Tapping Affirmation shows an affirmation
    Given the student is on the RESPONSE screen with bonus buttons
    When the student taps "Affirmation"
    Then the buttons are replaced with an affirmation
    And the response timer resets

  Scenario: Tapping elsewhere dismisses the response
    Given the student is on the RESPONSE screen with bonus buttons
    When the student taps outside both buttons
    Then the app transitions to the HOME screen

  Scenario: Content is randomly selected
    Given the student selects the same emotion multiple times
    When the RESPONSE screen is displayed each time
    Then the joke, fun fact, or affirmation may vary each time
```

## Feature: Anonymous Interaction Analytics

```gherkin
Feature: Zone click count tracking for research
  Anonymous per-day zone counts are displayed for admin review.

  Scenario: Zone count badges on home screen
    Given "show_zone_counts" is true in config.json
    And 5 Blue and 3 Red check-ins have occurred today
    When the HOME screen is displayed
    Then the Blue zone tile shows a small badge with "5"
    And the Red zone tile shows a small badge with "3"
    And Yellow and Green tiles show no badge (count is 0)

  Scenario: Badge updates after each check-in
    Given the Blue zone has 5 check-ins today
    When the student selects a Blue zone emotion
    Then the Blue zone badge updates to "6" on the next HOME screen

  Scenario: Counts are per-day only
    Given 10 check-ins occurred yesterday
    And 3 check-ins occurred today
    Then the zone badges show only today's 3 check-ins
```

## Feature: Admin Dashboard (On-Device)

```gherkin
Feature: PIN-protected on-device admin dashboard
  Teachers access analytics via a gear icon and PIN on the touchscreen.

  Scenario: Gear icon visible on home screen
    Given the app is on the HOME screen
    Then a small gear icon is visible in the top-right of the header

  Scenario: Tapping gear opens PIN entry
    Given "admin.pin_enabled" is true in config.json
    When the teacher taps the gear icon
    Then the ADMIN_PIN screen is displayed
    And a 4-digit PIN entry with number pad is shown

  Scenario: Correct PIN opens admin dashboard
    Given the ADMIN_PIN screen is displayed
    When the teacher enters the correct 4-digit PIN
    Then the ADMIN_DASHBOARD screen is displayed
    And a bar chart of today's zone counts is shown

  Scenario: Incorrect PIN shows error
    Given the ADMIN_PIN screen is displayed
    When the teacher enters an incorrect PIN
    Then "Incorrect PIN — try again" is shown briefly
    And the PIN entry is cleared

  Scenario: Cancel returns to home
    Given the ADMIN_PIN screen is displayed
    When the teacher taps the "C" (cancel) button
    Then the app transitions to the HOME screen

  Scenario: Admin dashboard shows bar chart
    Given the ADMIN_DASHBOARD screen is displayed
    Then four coloured bars represent Red, Blue, Yellow, Green zone counts
    And the count is shown above each bar
    And the date is displayed with navigation arrows

  Scenario: Date navigation
    Given the admin dashboard shows today's data
    When the teacher taps the "<" arrow
    Then the chart updates to show yesterday's data
    And the date label changes to yesterday's date
    When the teacher taps the ">" arrow
    Then the chart returns to today's data

  Scenario: Cannot navigate past today
    Given the admin dashboard shows today's data
    When the teacher taps the ">" arrow
    Then the date does not change

  Scenario: Back button exits admin
    Given the ADMIN_DASHBOARD screen is displayed
    When the teacher taps "< Back"
    Then the app transitions to the HOME screen
```

## Feature: Web Dashboard Analytics

```gherkin
Feature: Flask dashboard with date-based analytics
  The web dashboard includes a date picker and bar chart.

  Scenario: Date picker and bar chart
    Given the teacher opens http://127.0.0.1:8080
    Then a date picker input is shown
    And a bar chart displays zone counts for the selected date

  Scenario: Changing date updates the chart
    Given the teacher selects a different date in the picker
    Then the bar chart fetches /api/counts/YYYY-MM-DD
    And the bars update to show that date's zone counts

  Scenario: API returns date-specific counts
    Given 3 red and 2 green check-ins on 2026-03-29
    When a GET request is made to /api/counts/2026-03-29
    Then the response is {"red": 3, "green": 2}

  Scenario: API returns available dates
    When a GET request is made to /api/dates
    Then the response is a JSON list of date strings with data
```
