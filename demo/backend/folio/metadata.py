"""Generate the client-native schema for public, single-key resources."""

import yaml
from sqlalchemy import inspect

from models import EXPOSED


def admin_yaml(paths):
    resources = {}
    for model, label in EXPOSED.items():
        name = model._s_collection_name
        if f"/api/{name}" not in paths:
            raise ValueError(f"Missing collection for {name}")
        mapper = inspect(model)
        fields = []
        for column in mapper.columns:
            if column.primary_key or column.key not in model._s_jsonapi_attrs:
                continue
            fields.append(
                dict(
                    name=column.key,
                    type=column.type.python_type.__name__,
                    required=not column.nullable and column.default is None,
                    hide_edit=("PATCH" not in model.http_methods or column.key in {"client_id", "version"}),
                )
            )
        groups = []
        for rel in mapper.relationships:
            path = f"/api/{name}/{{object_id}}/{rel.key}"
            if rel.mapper.class_ in EXPOSED and path in paths:
                keys = rel.remote_side if rel.uselist else rel.local_columns
                groups.append(
                    dict(
                        name=rel.key,
                        resource=rel.mapper.class_._s_collection_name,
                        direction="tomany" if rel.uselist else "toone",
                        fks=sorted(str(col.key) for col in keys),
                    )
                )
                if not rel.uselist:
                    groups[-1]["disable_autoload"] = True
        resources[name] = dict(
            type=model._s_type, user_key=label, attributes=fields, tab_groups=groups
        )
    return yaml.safe_dump(dict(api_root="/api/", resources=resources), sort_keys=False)
