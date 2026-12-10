#!/usr/bin/env bash
set -euo pipefail

directory="$1"
repo="$GITHUB_REPOSITORY"
branch=observatory-forecast-data
if [[ ! -s "$directory/geography.json" ]]; then exit 0; fi
ref="repos/$repo/git/ref/heads/$branch"
if ! gh api "$ref" --silent; then
  gh api "repos/$repo/git/refs" -f "ref=refs/heads/$branch" -f "sha=$GITHUB_SHA" --silent
fi
parent="$(gh api "$ref" --jq '.object.sha')"
base_tree="$(gh api "repos/$repo/git/commits/$parent" --jq '.tree.sha')"
cutoff="$(jq -er '.reference_date' "$directory/geography.json")"
digest="$(jq -er '.release_sha256' "$directory/geography.json")"
[[ "$cutoff" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ && "$digest" =~ ^[a-f0-9]{64}$ ]]
round="forecast_rounds/by_geography/$cutoff-${digest:0:16}"

read_existing() {
  local path="$1"
  gh api -H 'Accept: application/vnd.github.raw+json' "repos/$repo/contents/$path?ref=$parent" 2>/dev/null
}

entries="$directory/entries.jsonl"
: > "$entries"
entry() {
  jq -nc --arg path "$1" --rawfile content "$2" '{path:$path,mode:"100644",type:"blob",content:$content}' >> "$entries"
}

latest_geo='forecast_rounds/by_geography/latest.json'
read_existing "$latest_geo" > "$directory/current_geo.json" || true
current_cutoff="$(jq -r '.reference_date // ""' "$directory/current_geo.json")"
current_digest="$(jq -r '.release_sha256 // ""' "$directory/current_geo.json")"
if [[ "$current_cutoff" < "$cutoff" || ( "$current_cutoff" == "$cutoff" && "$current_digest" != "$digest" ) ]]; then
  if read_existing "$round.json" > "$directory/round.json"; then
    # Reuse a previously issued version if the source series reverts.
    entry "$latest_geo" "$directory/round.json"
  else
    entry "$round.json" "$directory/geography.json"
    entry "$round.csv" "$directory/geography.csv"
    entry "$round-benchmark.csv" "$directory/benchmark.csv"
    entry "$latest_geo" "$directory/geography.json"
  fi
fi

latest_national='forecast_rounds/latest.json'
read_existing "$latest_national" > "$directory/current_national.json" || true
national_cutoff="$(jq -r '.reference_date // ""' "$directory/current_national.json")"
if [[ "$national_cutoff" < "$cutoff" ]]; then
  path="forecast_rounds/$cutoff.json"
  if read_existing "$path" > "$directory/national_round.json"; then
    entry "$latest_national" "$directory/national_round.json"
  else
    entry "$path" "$directory/national.json"
    entry "$latest_national" "$directory/national.json"
  fi
fi

if [[ ! -s "$entries" ]]; then exit 0; fi
jq -s --arg base_tree "$base_tree" '{base_tree:$base_tree,tree:.}' "$entries" > "$directory/tree.json"
tree="$(gh api --method POST "repos/$repo/git/trees" --input "$directory/tree.json" --jq '.sha')"
jq -n --arg tree "$tree" --arg parent "$parent" --arg message "Archive BDBV forecasts for $cutoff" \
  '{tree:$tree,parents:[$parent],message:$message}' > "$directory/commit.json"
commit="$(gh api --method POST "repos/$repo/git/commits" --input "$directory/commit.json" --jq '.sha')"
gh api --method PATCH "repos/$repo/git/refs/heads/$branch" -f "sha=$commit" -F force=false --silent
