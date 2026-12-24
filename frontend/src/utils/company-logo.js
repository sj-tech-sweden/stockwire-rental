// The company logo to show: the light one on a dark background and the dark one on a light background.
// Falls back to any other logo the company has, or ''.
export function pickCompanyLogo(profile, onDark, preferWide = false) {
  const small = [profile?.logo_light_small_url, profile?.logo_dark_small_url]
  const wide = [profile?.logo_light_wide_url, profile?.logo_dark_wide_url]
  const [first, second] = preferWide ? [wide, small] : [small, wide]
  const [best, other] = onDark ? [0, 1] : [1, 0]
  return [first[best], second[best], profile?.logo_url, second[other], first[other]]
    .map(value => String(value || '').trim())
    .find(Boolean) || ''
}
