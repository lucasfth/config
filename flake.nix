{
  description = "lucasfreytorreshanson's macOS + NixOS configuration";

  inputs = {
    nixpkgs.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    # Public pin: Gimle builds must not depend on a MacBook-local checkout.
    hermes-agent.url = "github:NousResearch/hermes-agent/4f19896848cf7d09d934ec99c12f1c2e6c7de6ec"; # v1.1.1
    darwin = {
      url = "github:LnL7/nix-darwin";
      inputs.nixpkgs.follows = "nixpkgs";
    };
    home-manager = {
      url = "github:nix-community/home-manager";
      inputs.nixpkgs.follows = "nixpkgs";
    };
  };

  outputs = {
    self,
    nixpkgs,
    darwin,
    home-manager,
    hermes-agent,
    ...
  }: let
    lib = nixpkgs.lib;
    mkHost = path: import path;

    hermesAgentFor = system: let
      pkgs = hermes-agent.inputs.nixpkgs.legacyPackages.${system};
      upstream = hermes-agent.packages.${system}.default;
    in
      # The pnpm store hash on Apple Silicon differs from upstream's.
      # Keep the upstream lockfile and pin the Darwin store separately.
      upstream.override {
        callPackage = path: args:
          pkgs.callPackage path (args
            // lib.optionalAttrs (toString path == "${hermes-agent}/nix/lib.nix") {
              fetchPnpmDeps = attrs:
                pkgs.fetchPnpmDeps (attrs
                  // {
                    hash = "sha256-6J+Tag4XzdXUjmBY8ygQQmidTLYntgLZbpq0AwRJzfI=";
                  });
            }
            // lib.optionalAttrs (toString path == "${hermes-agent}/nix/desktop.nix") {
              hermesNpmLib =
                args.hermesNpmLib
                // {
                  buildPnpmPackage = attrs:
                    args.hermesNpmLib.buildPnpmPackage (attrs
                      // {
                        patches =
                          (attrs.patches or [])
                          ++ [
                            ./configs/hermes-desktop/obel-mono.patch
                            ./configs/hermes-desktop/quiet-chat.patch
                          ];
                      });
                };
            });
      };

    mkDarwin = hostname: let
      host = mkHost ./nix/hosts/${hostname};
    in
      darwin.lib.darwinSystem {
        inherit (host) system;
        specialArgs = {
          inherit (host) homeDirectory hostname;
        };
        modules = [
          ./nix/darwin.nix
          home-manager.darwinModules.home-manager
          {
            networking.hostName = host.hostname;
            system.primaryUser = host.username;
            services.gimle.tailscaleAtBoot = nixpkgs.lib.mkDefault (host.tailscaleAtBoot or false);
            services.gimle.production = nixpkgs.lib.mkDefault (host.lokiProduction or false);
            services.gimle.auxiliary = nixpkgs.lib.mkDefault (host.lokiAuxiliary or false);
            services.gimle.dashboardAtBoot = nixpkgs.lib.mkDefault (host.lokiDashboardAtBoot or false);
            services.gimle.tailscaleAppAtLogin = nixpkgs.lib.mkDefault (host.tailscaleAppAtLogin or false);
            nixpkgs.config.allowUnfree = true;
            # sphinx 9.2 dropped python3.12; pip's conditional docs reference forces it during
            # the interpreter wrapper's propagated-module walk. Nothing here runs sphinx on 3.12.
            nixpkgs.config.problems.handlers.sphinx.unsupportedPython = "warn";
            home-manager.backupFileExtension = "before-nix";
            # Set home.stateVersion at home-manager top level (required by aerospace module)
            home-manager.sharedModules = [
              {home.stateVersion = host.stateVersion;}
              # Darwin Home Manager evaluates its own nixpkgs instance.
              {nixpkgs.config.allowUnfreePredicate = pkg: lib.getName pkg == "bws";}
              # Same sphinx/python3.12 downgrade for Home Manager's own nixpkgs instance.
              {nixpkgs.config.problems.handlers.sphinx.unsupportedPython = "warn";}
              # gnumake 4.2.1 (a mono nativeBuildInput) glob.c won't compile under the
              # newer clang: C23 K&R prototypes plus an incompatible-pointer error in the
              # glob realloc call. Relax both diagnostics so mono builds.
              {
                nixpkgs.overlays = [
                  (final: prev: {
                    gnumake42 = prev.gnumake42.overrideAttrs (old: {
                      NIX_CFLAGS_COMPILE =
                        (old.NIX_CFLAGS_COMPILE or "")
                        + " -Wno-error=incompatible-pointer-types -Wno-error=deprecated-non-prototype";
                    });
                  })
                  # sphinx 9.2.0 is marked disabled for python<3.13 and its test
                  # conftest calls sys._is_gil_enabled() (3.13+), which crashes the
                  # pytest session under python3.12. The sphinx-hook build pulls in
                  # the base nixpkgs python3.12 sphinx, so override it here (not via
                  # python312.nix, which only reaches the home-env copy). Skip its
                  # test phase; the runtime is fine on 3.12.
                  (final: prev: {
                    python312 = prev.python312.override {
                      packageOverrides = fp: pp: {
                        sphinx = pp.sphinx.overridePythonAttrs (old: {
                          doCheck = false;
                        });
                      };
                    };
                  })
                ];
              }
              ({lib, ...}: {
                home.homeDirectory = lib.mkForce host.homeDirectory;
              })
            ];
            home-manager.extraSpecialArgs = {
              flakeDir = self;
              inherit (host) username hostname homeDirectory stateVersion;
            };
            home-manager.useUserPackages = true;
            home-manager.users.${host.username} = import ./nix/home.nix;
          }
        ];
      };

    mkNixOS = hostname: let
      host = mkHost ./nix/hosts/${hostname};
    in
      nixpkgs.lib.nixosSystem {
        inherit (host) system;
        modules = [
          ./nix/nixos.nix
          home-manager.nixosModules.home-manager
          {
            networking.hostName = host.hostname;
            nixpkgs.config.allowUnfree = true;
            nixpkgs.config.problems.handlers.sphinx.unsupportedPython = "warn";
            home-manager.backupFileExtension = "before-nix";
            # Set home.stateVersion at home-manager top level (required by aerospace module)
            home-manager.sharedModules = [
              {home.stateVersion = host.stateVersion;}
            ];
            home-manager.extraSpecialArgs = {
              flakeDir = self;
              inherit (host) username hostname homeDirectory stateVersion;
            };
            home-manager.useUserPackages = true;
            home-manager.users.${host.username} = import ./nix/home.nix;
          }
        ];
      };
    mkHome = hostname: let
      host = mkHost ./nix/hosts/${hostname};
      pkgs = nixpkgs.legacyPackages.${host.system};
    in
      home-manager.lib.homeManagerConfiguration {
        inherit pkgs;
        modules = [
          {home.stateVersion = host.stateVersion or "25.05";}
          ./nix/hosts/${hostname}/home.nix
        ];
      };
  in {
    packages.aarch64-darwin.hermes-desktop = (hermesAgentFor "aarch64-darwin").hermesDesktop;

    darwinConfigurations."lucas-macbook-pro" = mkDarwin "lucas-macbook-pro";
    darwinConfigurations."gimle" = mkDarwin "gimle";

    nixosConfigurations."freyr" = mkNixOS "freyr";

    homeConfigurations."ecoray-admin@mimer" = mkHome "mimer";
  };
}
