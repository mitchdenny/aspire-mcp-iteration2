#:sdk Aspire.AppHost.Sdk@13.1.0-pr.13343.g580cd576
#:package Aspire.Hosting.JavaScript@13.1.0-pr.13343.g580cd576
#:package Aspire.Hosting.Python@13.1.0-pr.13343.g580cd576
#:package Aspire.Hosting.Redis@13.1.0-pr.13343.g580cd576
#:package Aspire.Hosting.PostgreSQL@13.1.0-pr.13343.g580cd576

var builder = DistributedApplication.CreateBuilder(args);

var cache = builder.AddRedis("cache");

// PostgreSQL with weather database
// Note: Tables and seed data are created by the weather-sync service on startup
var postgres = builder.AddPostgres("postgres")
    .WithLifetime(ContainerLifetime.Persistent)
    .WithPgWeb();

var weatherDb = postgres.AddDatabase("weather");

// Weather sync service - fetches weather data from OpenWeatherMap
var weatherSync = builder.AddUvicornApp("weather-sync", "./weather-sync", "main:app")
    .WithUv()
    .WithReference(weatherDb)
    .WaitFor(weatherDb);

var app = builder.AddUvicornApp("app", "./app", "main:app")
    .WithUv()
    .WithExternalHttpEndpoints()
    .WithReference(cache)
    .WaitFor(cache)
    .WithReference(weatherDb)
    .WaitFor(weatherDb)
    .WithHttpHealthCheck("/health");

var frontend = builder.AddViteApp("frontend", "./frontend")
    .WithReference(app)
    .WaitFor(app);

app.PublishWithContainerFiles(frontend, "./static");

builder.Build().Run();
