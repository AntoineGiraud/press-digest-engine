import typer

from . import analyze, check_profile, collect, render, seed

app = typer.Typer(help="Moteur de veille presse quotidienne assistée par IA.")

app.command("check-profile")(check_profile.check_profile)
app.command()(seed.seed)
app.command()(collect.collect)
app.command()(analyze.analyze)
app.command()(render.render)
