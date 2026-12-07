# 持续运行与验收

工作流：.github/workflows/open-integration.yml；每 6 小时（UTC 23 分）以及相关代码推送触发，支持手工 dispatch。使用 GitHub hosted runner 和只读仓库权限。分 4 路资源可达性巡检、4 路文献发现、1 路 API 探测、1 路回归测试。每轮 artifacts 保留 30 天。长期核心证据以审查后的仓库记录为准；不把每次全部临时结果写回 main，避免触发循环和仓库膨胀。

## 已确认首次运行
- Run: https://github.com/PolyFT/Polymer-Pyrolysis-Combustion-Agent/actions/runs/47820437531
- Head: c4710ae0f26f7fe98d3ecabe646f137da996833c
- GitHub 返回 completed/success；10 个作业均 success；10 份 artifacts 已列出（endpoint-probes、baseline-regression、四份 resource-audit、四份 literature-discovery）。
- 说明：资源检查和文献查询在单项异常时会记录失败并继续，因此 workflow success 不等于各 endpoint 成功。尚未审查 artifacts 内部逐项结果。
- 后续推送 11f23a573834a31514fce10663ee1189822de492 的 run 47820608469 在检查时为 queued，不算完成。

另有 ChatGPT 定期科研推进任务，6 小时检查一次实际 GitHub 状态、审查结果、增量开发和提交；无进展不重复通知。特殊计算环境由本地队列处理，当前未连接本地电脑。
