defmodule ObanChaos.MixProject do
  use Mix.Project
  def project, do: [app: :oban_chaos, version: "0.1.0", elixir: "~> 1.18", deps: deps()]
  def application, do: [mod: {ObanChaos.Application, []}, extra_applications: [:logger]]
  defp deps, do: [{:oban, "2.24.2"}, {:ecto_sql, "~> 3.14"}, {:postgrex, "~> 0.23.0"}, {:jason, "~> 1.4"}]
end
