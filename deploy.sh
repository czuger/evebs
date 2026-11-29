rsync -avz --progress \
  --exclude='__pycache__/' \
  --exclude='*.pyc' \
  --exclude='*.pyo' \
  --exclude='*.pyd' \
  --exclude='.Python' \
  --exclude='*.so' \
  --exclude='.pytest_cache/' \
  --exclude='*.egg-info/' \
  --exclude='build/' \
  --exclude='dist/' \
  --exclude='.idea/' \
  --exclude='.git/' \
  --exclude='databases' \
  --exclude='config.json' \
  --exclude='*.json' \
  --exclude='*.yaml' \
  --exclude='*.log' \
  --exclude='*.log.*' \
  --exclude='old' \
  ./ nuc150:/home/ced/python/evebs/
  
ssh nuc150 "cd /home/ced/python/evebs/docker// && bash set_secret_key.bash"
ssh nuc150 "cd /home/ced/python/evebs/docker// && bash create_network.sh"

# Web and daemon run side by side. --remove-orphans drops the old one-shot containers
# (app-eve-public-orders, app-eve-markets-forecast); the daemon may take up to 10 min to
# stop if it is in the middle of a long task.
ssh nuc150 "cd /home/ced/python/evebs/docker/ && docker compose up -d --build --force-recreate --remove-orphans app-eve app-eve-daemon"

# Recreating app-twitter gives it a new IP; nginx caches the old upstream IP, so reload
# it to re-resolve (otherwise /twitter/ returns "Host is unreachable" until next reload).
ssh nuc150 "docker exec nginx-proxy nginx -s reload"