--[[
Turn the chapters' fixed lead-ins into Quarto callout boxes at render time, in both languages:

  At a glance / Sekilas                         -> tip box titled with the lead-in (its list goes inside)
  Learning objectives. / Tujuan pembelajaran.   -> note box titled with the lead-in (its list goes inside)
  Look before moving on. / Lihat dulu ...       -> light box, paragraph kept as written
  Slow cell / Sel lambat                         -> warning box, paragraph kept as written
  Before running / Sebelum menjalankan,
  One extra step on Windows. / Satu langkah ... -> important box, paragraph kept as written

Like ledger-links.lua, the notebooks keep plain text, so they read normally in Jupyter and on GitHub and
their translation fingerprints do not change. A lead-in is the bold text that opens a paragraph.
]]

local TITLED = {
  ["At a glance"] = "tip", ["Sekilas"] = "tip",
  ["Learning objectives."] = "note", ["Tujuan pembelajaran."] = "note",
}
local KEPT = {
  ["Look before moving on."] = "look", ["Lihat dulu sebelum lanjut."] = "look",
  ["Slow cell"] = "warning", ["Slow cell:"] = "warning", ["Sel lambat"] = "warning", ["Sel lambat:"] = "warning",
  ["Before running"] = "important", ["Sebelum menjalankan"] = "important",
  ["One extra step on Windows."] = "important", ["Satu langkah tambahan di Windows."] = "important",
}

local function lead_in(block)
  if block.t ~= "Para" or #block.content == 0 or block.content[1].t ~= "Strong" then return nil end
  return pandoc.utils.stringify(block.content[1])
end

local function look_box(content)
  return pandoc.Div(content, pandoc.Attr("", {"callout-look"}))
end

function Blocks(blocks)
  local out = pandoc.List()
  local i = 1
  while i <= #blocks do
    local b = blocks[i]
    local key = lead_in(b)
    if key and TITLED[key] then
      local rest = pandoc.List()
      for j = 2, #b.content do rest:insert(b.content[j]) end
      while #rest > 0 and (rest[1].t == "Space" or rest[1].t == "SoftBreak") do rest:remove(1) end
      local content = pandoc.List()
      if #rest > 0 then content:insert(pandoc.Para(rest)) end
      local nxt = blocks[i + 1]
      if nxt and (nxt.t == "BulletList" or nxt.t == "OrderedList") then
        content:insert(nxt)
        i = i + 1
      end
      out:insert((quarto.Callout({type = TITLED[key], title = (key:gsub("%.$", "")), content = content})))
    elseif key and KEPT[key] == "look" then
      out:insert(look_box({b}))
    elseif key and KEPT[key] then
      out:insert((quarto.Callout({type = KEPT[key], content = {b}, appearance = "simple"})))
    else
      out:insert(b)
    end
    i = i + 1
  end
  return out
end
