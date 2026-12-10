--[[
Language pairing, run on every page at render time. Adapted from osgeo.id (osgeoid/osgeoid.github.io).

English pages live under en/, Indonesian pages under id/, at mirrored paths. Pages outside both folders
(the root index.qmd language redirect) are skipped. For each page this filter finds its counterpart in
the other language:

  1. A placeholder page (en/untranslated/ or id/untranslated/, written by tools/prepare.py for a chapter
     that does not exist yet in that language) names the real page in `untranslated-of:`. The toggle
     goes there, and the placeholder is kept out of search engines.
  2. Otherwise the mirrored path is tried, with either extension: en/01-x.ipynb <-> id/01-x.ipynb or
     id/01-x.qmd. A chapter can be a notebook in one language and a plain page in the other.
  3. Otherwise, if the other language has a placeholder for this page, the toggle goes to it.
  4. Otherwise the page has no counterpart and the toggle goes to the other language's home page.

The result is written into the page head: <link rel="alternate" hreflang="..."> for search engines (real
counterparts only), and <meta name="osgeoid:translation"> or <meta name="osgeoid:fallback"> holding a
relative link, which assets/html/lang-switcher.html reads to set the EN/ID toggle in the navbar.

The absolute base URL for hreflang comes from `osgeoid.site-url` in _quarto.yml.
]]

local function norm(p)
  return (p:gsub("\\", "/"))
end

local function exists(path)
  local f = io.open(path, "r")
  if f then
    f:close()
    return true
  end
  return false
end

local function to_html(p)
  return (p:gsub("%.qmd$", ".html"):gsub("%.ipynb$", ".html"):gsub("%.md$", ".html"))
end

local function stem(p)
  return (p:gsub("%.qmd$", ""):gsub("%.ipynb$", ""):gsub("%.md$", ""))
end

function Meta(meta)
  local proj = norm(quarto.project.directory or "")
  local input = norm(quarto.doc.input_file or "")
  if proj == "" or input == "" or input:sub(1, #proj) ~= proj then
    return meta
  end

  local rel = input:sub(#proj + 2)            -- e.g. "id/01-first-steps.ipynb"
  local this_lang = rel:match("^(en)/") or rel:match("^(id)/")
  if not this_lang then
    return meta
  end
  local is_id = this_lang == "id"
  local base = rel:sub(4)                      -- path without the en/ or id/ prefix
  local other_prefix = (is_id and "en" or "id") .. "/"
  local offset = quarto.project.offset or "."

  local real, fallback = nil, nil
  if meta["untranslated-of"] then
    fallback = pandoc.utils.stringify(meta["untranslated-of"])
  else
    for _, ext in ipairs({".ipynb", ".qmd", ".md"}) do
      local c = other_prefix .. stem(base) .. ext
      if exists(proj .. "/" .. c) then
        real = c
        break
      end
    end
    if not real then
      local placeholder = other_prefix .. "untranslated/" .. stem(base) .. ".qmd"
      if exists(proj .. "/" .. placeholder) then
        fallback = placeholder
      elseif exists(proj .. "/" .. other_prefix .. "index.qmd") then
        fallback = other_prefix .. "index.qmd"
      end
    end
  end

  local site = ""
  if meta.osgeoid and meta.osgeoid["site-url"] then
    site = pandoc.utils.stringify(meta.osgeoid["site-url"]):gsub("/*$", "/")
  end

  local head = {}
  if real then
    table.insert(head, '<meta name="osgeoid:translation" content="' .. offset .. "/" .. to_html(real) .. '">')
    if site ~= "" then
      local self_url, other_url = site .. to_html(rel), site .. to_html(real)
      table.insert(head, '<link rel="alternate" hreflang="' .. this_lang .. '" href="' .. self_url .. '">')
      table.insert(head, '<link rel="alternate" hreflang="' .. (is_id and "en" or "id") .. '" href="' .. other_url .. '">')
      table.insert(head, '<link rel="alternate" hreflang="x-default" href="' .. (is_id and other_url or self_url) .. '">')
    end
  elseif fallback then
    table.insert(head, '<meta name="osgeoid:fallback" content="' .. offset .. "/" .. to_html(fallback) .. '">')
  end
  if meta["untranslated-of"] then
    table.insert(head, '<meta name="robots" content="noindex">')
  end

  if #head > 0 then
    quarto.doc.include_text("in-header", table.concat(head, "\n"))
  end
  return meta
end
