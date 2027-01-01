"""Settings that must be in place before agora is imported."""

import os

# rich cuts a path that is longer than the line (80 columns by default) in the middle: "b ad.json". A test that
# looks for a file name in the output would then pass or fail with the length of the temporary folder.
os.environ["COLUMNS"] = "200"
