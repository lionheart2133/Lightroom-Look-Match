# 自定义参考样张库 (`assets/custom/`)

你可以把任何自己喜欢的电影截图、摄影师样张或成片参考图（`.jpg` / `.jpeg` / `.png`）放入本目录，然后运行注册脚本将其纳入 `lightroom-look-match` 的混合检索库：

```powershell
python scripts/add_custom_look.py ^
  --image "assets/custom/my_film_ref.jpg" ^
  --name "我的胶片青橙参考" ^
  --creator "自备样张" ^
  --mood-tags "电影感,青橙,夜景" ^
  --scene-tags "街头,人像" ^
  --notes "暗部偏青绿，高光肤色保留暖调，黑位略微抬起。"
```

注册后，脚本会自动提取该图的 CIELAB 三区色偏、影调曲线与 8 色相指纹并写入 `references/custom-index.json`，之后在 `search_looks.py` 中会与尼康云创（142 套）、松下 LUMIX LUT（53 套）一起参与检索和 Contact Sheet 拼图展示。
