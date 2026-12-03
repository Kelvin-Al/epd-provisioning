#!/usr/bin/env bash
set -euo pipefail
case_dir=$(mktemp -d)
trap 'rm -f -- "$case_dir/lock.sh" "$case_dir/full.sh" "$case_dir/allocation.flock" "$case_dir/unrelated.flock"; rmdir -- "$case_dir"' EXIT
export EPD_CAMPAIGN_ROOT="$case_dir"
printf '%s' 'IyBUaGUgc2JhdGNoIHRlbXBsYXRlIGFscmVhZHkgaG9sZHMgZmQgOS4gUmV1c2UgaXRzIG9wZW4gZmlsZSBkZXNjcmlwdGlvbjsKIyByZW9wZW5pbmcgdGhlIHNhbWUgZmlsZSB3b3VsZCBjb250ZW5kIHdpdGggdGhhdCBpbmhlcml0ZWQgbG9jay4KaWYgW1sgL3Byb2Mvc2VsZi9mZC85IC1lZiAiJEVQRF9DQU1QQUlHTl9ST09UL2FsbG9jYXRpb24uZmxvY2siIF1dOyB0aGVuCiAgICBpZiAhIGZsb2NrIC1uIDk7IHRoZW4gZXhpdCAwOyBmaQplbHNlCiAgICBleGVjIDg+IiRFUERfQ0FNUEFJR05fUk9PVC9hbGxvY2F0aW9uLmZsb2NrIgogICAgaWYgISBmbG9jayAtbiA4OyB0aGVuIGV4aXQgMDsgZmkKZmkKCnByaW50ZiAnJXNcbicgYWNxdWlyZWQKaWYgZmxvY2sgLW4gIiRFUERfQ0FNUEFJR05fUk9PVC9hbGxvY2F0aW9uLmZsb2NrIiB0cnVlOyB0aGVuIGV4aXQgODA7IGZpCg==' | base64 -d > "$case_dir/lock.sh"
printf '%s' 'IyEvdXNyL2Jpbi9lbnYgYmFzaApzZXQgLWVvIHBpcGVmYWlsCnNvdXJjZSAvZXRjL3Byb2ZpbGUuZC9tb2R1bGVzLnNoCm1vZHVsZSBsb2FkIGFwcHRhaW5lcgpzZXQgLXUKIyBUaGUgc2JhdGNoIHRlbXBsYXRlIGFscmVhZHkgaG9sZHMgZmQgOS4gUmV1c2UgaXRzIG9wZW4gZmlsZSBkZXNjcmlwdGlvbjsKIyByZW9wZW5pbmcgdGhlIHNhbWUgZmlsZSB3b3VsZCBjb250ZW5kIHdpdGggdGhhdCBpbmhlcml0ZWQgbG9jay4KaWYgW1sgL3Byb2Mvc2VsZi9mZC85IC1lZiAiJEVQRF9DQU1QQUlHTl9ST09UL2FsbG9jYXRpb24uZmxvY2siIF1dOyB0aGVuCiAgICBpZiAhIGZsb2NrIC1uIDk7IHRoZW4gZXhpdCAwOyBmaQplbHNlCiAgICBleGVjIDg+IiRFUERfQ0FNUEFJR05fUk9PVC9hbGxvY2F0aW9uLmZsb2NrIgogICAgaWYgISBmbG9jayAtbiA4OyB0aGVuIGV4aXQgMDsgZmkKZmkKcHJpbnRmICclc1xuJyAiJFNMVVJNX0pPQl9JRCIgPiAiJEVQRF9DQU1QQUlHTl9ST09UL2FjdGl2ZS1qb2ItaWQiCmNsZWFudXBfbWFya2VyKCkgewogICAgaWYgW1sgLWYgIiRFUERfQ0FNUEFJR05fUk9PVC9hY3RpdmUtam9iLWlkIiBdXSAmJiBbWyAiJChjYXQgIiRFUERfQ0FNUEFJR05fUk9PVC9hY3RpdmUtam9iLWlkIikiID09ICIkU0xVUk1fSk9CX0lEIiBdXTsgdGhlbgogICAgICAgIHJtIC0tICIkRVBEX0NBTVBBSUdOX1JPT1QvYWN0aXZlLWpvYi1pZCIKICAgIGZpCn0KdHJhcCBjbGVhbnVwX21hcmtlciBFWElUCmV4cG9ydCBIRl9IT01FPSIkRVBEX0hGX0NBQ0hFIiBIRl9IVUJfT0ZGTElORT0xIFRSQU5TRk9STUVSU19PRkZMSU5FPTEKZXhwb3J0IEhGX0hVQl9ESVNBQkxFX1RFTEVNRVRSWT0xIFZMTE1fTk9fVVNBR0VfU1RBVFM9MSBQWVRIT05VTkJVRkZFUkVEPTEKZXhwb3J0IFZMTE1fRU5BQkxFX0NVREFfQ09NUEFUSUJJTElUWT0wIEFQUFRBSU5FUkVOVl9WTExNX0VOQUJMRV9DVURBX0NPTVBBVElCSUxJVFk9MApta2RpciAtcCAiJEVQRF9DQU1QQUlHTl9ST09UL2NvbnRhaW5lci10bXAiCmV4cG9ydCBBUFBUQUlORVJfVE1QRElSPSIkRVBEX0NBTVBBSUdOX1JPT1QvY29udGFpbmVyLXRtcCIKc2hhMjU2c3VtICIkRVBEX1NJRiIgfCBhd2sgJ3twcmludCAkMX0nID4gIiRFUERfQ0FNUEFJR05fUk9PVC9ydW50aW1lLWNvbnRhaW5lci5zaGEyNTYiCmNtcCAiJEVQRF9DQU1QQUlHTl9ST09UL3J1bnRpbWUtY29udGFpbmVyLnNoYTI1NiIgIiRFUERfQ0FNUEFJR05fUk9PVC9jb2RlL2V2aWRlbmNlLzIwMjYxMjA0LWljbWwvcXVhbGlmaWNhdGlvbi9jb250YWluZXIuc2hhMjU2IgphcHB0YWluZXIgZXhlYyAtLW52IC0tYmluZCAiJEVQRF9TT1VSQ0U6JEVQRF9TT1VSQ0U6cm8iIC0tYmluZCAiJEhGX0hPTUU6JEhGX0hPTUUiIFwKICAgIC0tYmluZCAiJEVQRF9DQU1QQUlHTl9ST09UOiRFUERfQ0FNUEFJR05fUk9PVCIgXAogICAgLS1iaW5kICIkKGRpcm5hbWUgIiRFUERfQ0FNUEFJR05fUk9PVCIpL2VwZC1tbW11LW1ldGhvZC1ueFpjS1M6JChkaXJuYW1lICIkRVBEX0NBTVBBSUdOX1JPT1QiKS9lcGQtbW1tdS1tZXRob2QtbnhaY0tTOnJvIiBcCiAgICAiJEVQRF9TSUYiIGJhc2ggIiRFUERfQ0FNUEFJR05fUk9PVC9ydW5faW5zaWRlLnNoIgo=' | base64 -d > "$case_dir/full.sh"
bash -n "$case_dir/full.sh"
printf '{"case":"full_template_bash_syntax","result":"PASS"}\n'
(
    exec 9>"$case_dir/allocation.flock"
    flock -n 9
    exec 8>"$case_dir/allocation.flock"
    if flock -n 8; then exit 81; fi
)
printf '{"case":"old_double_open_reproduced_collision","result":"PASS"}\n'
(
    exec 9>"$case_dir/allocation.flock"
    flock -n 9
    result=$(bash "$case_dir/lock.sh")
    [[ "$result" == acquired ]]
)
printf '{"case":"fixed_child_reuses_inherited_fd9","result":"PASS"}\n'
(
    exec 9>&-
    result=$(bash "$case_dir/lock.sh")
    [[ "$result" == acquired ]]
)
printf '{"case":"direct_entry_acquires_fd8","result":"PASS"}\n'
(
    exec 9>"$case_dir/unrelated.flock"
    flock -n 9
    result=$(bash "$case_dir/lock.sh")
    [[ "$result" == acquired ]]
)
printf '{"case":"unrelated_fd9_falls_back_to_fd8","result":"PASS"}\n'
(
    exec 8>"$case_dir/allocation.flock"
    flock -n 8
    result=$(exec 8>&-; exec 9>&-; bash "$case_dir/lock.sh")
    [[ -z "$result" ]]
)
printf '{"case":"separate_entry_cannot_enter_held_lock","result":"PASS"}\n'
flock -n "$case_dir/allocation.flock" true
printf '{"case":"kernel_releases_lock_after_scope","result":"PASS"}\n'
