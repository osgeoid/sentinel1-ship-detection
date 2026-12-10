--[[
Build the "At a glance" box of a chapter from its front matter, in the page's language:

  glance:
    build: "a map of ..."           -> You will build / Yang akan Anda bangun
    needs: "Chapter 1 completed"    -> You need / Yang Anda perlukan
    time: "about 2 minutes"         -> Time to run / Waktu eksekusi
    level: "beginner"               -> Level / Tingkat

Any of the four can be left out or left empty. The box goes right after the chapter's first heading.
]]

local LABELS = {
  en = {title = "At a glance", build = "You will build", needs = "You need", time = "Time to run", level = "Level"},
  id = {title = "Sekilas", build = "Yang akan Anda bangun", needs = "Yang Anda perlukan", time = "Waktu eksekusi", level = "Tingkat"},
}
local ORDER = {"build", "needs", "time", "level"}

function Pandoc(doc)
  local g = doc.meta.glance
  if not g then return doc end
  local lang = pandoc.utils.stringify(doc.meta.lang or "en")
  local L = LABELS[lang] or LABELS.en
  local items = pandoc.List()
  for _, key in ipairs(ORDER) do
    if g[key] and pandoc.utils.stringify(g[key]) ~= "" then
      local value = g[key]
      local inlines = pandoc.List({pandoc.Strong(L[key] .. ":"), pandoc.Space()})
      if pandoc.utils.type(value) == "Inlines" then
        inlines:extend(value)
      else
        inlines:insert(pandoc.Str(pandoc.utils.stringify(value)))
      end
      items:insert({pandoc.Plain(inlines)})
    end
  end
  if #items == 0 then return doc end
  local box = quarto.Callout({type = "tip", title = L.title, content = {pandoc.BulletList(items)}})
  local at = 1
  for i, b in ipairs(doc.blocks) do
    if b.t == "Header" and b.level == 1 then at = i + 1 break end
    if i > 5 then break end
  end
  doc.blocks:insert(at, box)
  return doc
end
