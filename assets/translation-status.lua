--[[
Put a notice at the top of a translated chapter whose source chapter has changed since it was translated.

tools/prepare.py compares each translation's `translated-from:` fingerprint with its source page and
writes the result to _translation-status.json. A page marked "stale" (source changed) or "unstamped"
(never stamped with tools/translations.py stamp) gets the notice, with a link to the source page.
]]

local TEXT = {
  en = {
    stale = "The Indonesian version of this chapter has changed since this translation was made, so parts of it may be out of date.",
    unstamped = "This translation has not been checked against the current Indonesian version of the chapter.",
    link = "Read the Indonesian version",
  },
  id = {
    stale = "Versi bahasa Inggris bab ini telah berubah sejak terjemahan ini dibuat, sehingga sebagian isinya mungkin sudah tidak mutakhir.",
    unstamped = "Terjemahan ini belum diperiksa terhadap versi bahasa Inggris bab ini yang terbaru.",
    link = "Baca versi bahasa Inggris",
  },
}

local status = nil

local function load_status(proj)
  if status then return status end
  status = {}
  local f = io.open(proj .. "/_translation-status.json", "r")
  if f then
    local ok, data = pcall(pandoc.json.decode, f:read("*a"))
    f:close()
    if ok and data then status = data end
  end
  return status
end

local function to_html(p)
  return (p:gsub("%.qmd$", ".html"):gsub("%.ipynb$", ".html"))
end

function Pandoc(doc)
  local proj = (quarto.project.directory or ""):gsub("\\", "/")
  local input = (quarto.doc.input_file or ""):gsub("\\", "/")
  if proj == "" or input:sub(1, #proj) ~= proj then return doc end
  local rel = input:sub(#proj + 2)
  local s = load_status(proj)[rel]
  if not s or s.status == "current" then return doc end

  local lang = pandoc.utils.stringify(doc.meta.lang or "en")
  local T = TEXT[lang] or TEXT.en
  local href = (quarto.project.offset or ".") .. "/" .. to_html(s.source)
  local para = pandoc.Para({
    pandoc.Str(T[s.status] or T.stale), pandoc.Space(),
    pandoc.Link(T.link, href, "", {hreflang = (lang == "id") and "en" or "id"}), pandoc.Str("."),
  })
  local box = quarto.Callout({type = "warning", content = {para}, appearance = "simple"})
  local at = 1
  for i, b in ipairs(doc.blocks) do
    if b.t == "Header" and b.level == 1 then at = i + 1 break end
    if i > 5 then break end
  end
  doc.blocks:insert(at, box)
  return doc
end
